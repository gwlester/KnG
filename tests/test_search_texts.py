"""What Bing Webmaster Tools checks: every image has a text, every page one h1 and a description of a length that search engines show."""

import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WWW = ROOT / "www"
sys.path.insert(0, str(ROOT / "src"))

import build_blog  # noqa: E402


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.without_text, self.headings, self.descriptions = [], 0, []
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "img" and not (attrs.get("alt") or "").strip():
            self.without_text.append(attrs.get("src"))
        self.headings += tag == "h1"
        if tag == "meta" and attrs.get("name") == "description":
            self.descriptions.append(attrs["content"])


class SearchTextTests(unittest.TestCase):
    def test_every_page(self):
        for path in sorted(WWW.rglob("*.html")):
            with self.subTest(page=str(path.relative_to(WWW))):
                page = Page(path)
                self.assertEqual(page.without_text, [])
                self.assertEqual(page.headings, 1)
                self.assertEqual(len(page.descriptions), 1)
                self.assertGreaterEqual(len(page.descriptions[0]), 25)
                self.assertLessEqual(len(page.descriptions[0]), 160, page.descriptions[0])

    def test_a_long_summary_is_cut_after_a_word(self):
        self.assertEqual(build_blog.search_description("Short."), "Short.")
        cut = build_blog.search_description("word, " * 60)
        self.assertLessEqual(len(cut), 160)
        self.assertTrue(cut.endswith("word..."))


if __name__ == "__main__":
    unittest.main()
