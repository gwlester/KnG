#!/usr/bin/env python3
"""Tell search engines which public pages a release changed (IndexNow).

    python3 src/indexnow.py <new www folder> [<old www folder>] [--dry-run]

Run by deploy-to-aws.yml and rollback.yml after the live switch, through
.github/scripts/announce_changes.sh. IndexNow passes the news on to Bing and
others that take part, not to Google. Without an old folder, or when the old
one had no key file yet, every public page is announced.

The public pages are those that can be reached by links from the home page,
so activate.html and beta-testing.html, which are only given out, stay out.

The key is the name of the <32 hex digits>.txt file in www/, which holds the
same digits. It is meant to be public: it shows that whoever announces pages
can also put files on the site."""

import html as html_lib
import json
import re
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlsplit

SITE_URL = "https://www.kng-consulting.com"
ENDPOINT = "https://api.indexnow.org/indexnow"
HEADERS = {"Content-Type": "application/json; charset=utf-8", "User-Agent": "release-script"}
# The menu and footer are on every page: a new entry there is not news about each of them.
CHROME_RE = re.compile(r"<!-- SITE_(HEADER|FOOTER)_START -->.*?<!-- SITE_\1_END -->", re.DOTALL)
NOT_TEXT_RE = re.compile(r"<(script|style)\b.*?</\1>|<!--.*?-->|<[^>]*>", re.DOTALL)
DESCRIPTION_RE = re.compile(r'<meta\s+name="description"\s+content="([^"]*)"')


def words(page: str) -> str:
    """What a page says: its description, title and text, without markup."""
    page = CHROME_RE.sub(" ", page)
    return html_lib.unescape(" ".join([*DESCRIPTION_RE.findall(page), *NOT_TEXT_RE.sub(" ", page).split()]))


def public_pages(www: Path) -> dict[str, str]:
    """Address -> words, for every page reachable by links from the home page."""
    found: dict[str, str] = {}
    todo = ["index.html"]
    while todo:
        name = todo.pop()
        url = f"{SITE_URL}/{'' if name == 'index.html' else name}"
        if url in found or not name.endswith(".html") or not (www / name).is_file():
            continue
        page = (www / name).read_text(encoding="utf-8")
        found[url] = words(page)
        for href in re.findall(r'href="([^"]+)"', page):
            link = urlsplit(urljoin(f"{SITE_URL}/{name}", html_lib.unescape(href)))
            if link.netloc == urlsplit(SITE_URL).netloc:
                todo.append(link.path.lstrip("/") or "index.html")
    return found


def find_key(www: Path) -> str | None:
    return next((p.stem for p in sorted(www.glob("*.txt")) if re.fullmatch(r"[0-9a-f]{32}", p.stem)), None)


def changed(new: Path, old: Path | None) -> list[str]:
    """Addresses that are new, say something else, or are gone."""
    now = public_pages(new)
    was = public_pages(old) if old and find_key(old) else {}
    return sorted(url for url in now | was if now.get(url) != was.get(url))


def fetch(url: str) -> str:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=20) as r:
            return r.read().decode("utf-8", "replace")
    except OSError:
        return ""


def wait_until_live(key: str, url: str, expected: str | None, tries: int = 40, pause: float = 15) -> bool:
    """CloudFront takes some minutes to switch over: announcing a page earlier would show the old one."""
    for n in range(tries):
        if n:
            time.sleep(pause)
        if fetch(f"{SITE_URL}/{key}.txt").strip() == key and (expected is None or words(fetch(url)) == expected):
            return True
    return False


def announce(key: str, urls: list[str]) -> int:
    body = {"host": urlsplit(SITE_URL).netloc, "key": key, "keyLocation": f"{SITE_URL}/{key}.txt", "urlList": urls}
    request = urllib.request.Request(ENDPOINT, json.dumps(body).encode(), HEADERS)
    with urllib.request.urlopen(request, timeout=20) as r:
        return r.status


def main(args: list[str]) -> int:
    folders = [Path(a) for a in args if a != "--dry-run"]
    new, old = folders[0], folders[1] if len(folders) > 1 else None
    key, urls = find_key(new), changed(new, old)
    if not key:
        print("IndexNow: this release has no key file, nothing announced.")
        return 0
    if not urls:
        print("IndexNow: no public page has changed.")
        return 0
    print("\n".join(["IndexNow: new, changed or removed pages:", *urls]))
    if "--dry-run" in args:
        return 0
    pages = public_pages(new)
    first = next((u for u in urls if u in pages), urls[0])
    if not wait_until_live(key, first, pages.get(first)):
        print("::warning::IndexNow: the live site does not show this release yet, nothing announced.")
        return 1
    try:
        print(f"IndexNow: told about {len(urls)} page(s), answer {announce(key, urls)}.")
    except OSError as e:
        print(f"::warning::IndexNow could not be told: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
