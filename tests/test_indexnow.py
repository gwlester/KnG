import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import indexnow  # noqa: E402

KEY = "0123456789abcdef" * 2
SITE = indexnow.SITE_URL


class IndexNowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def site(self, name, key=True, menu="Menu", **pages):
        www = self.tmp / name
        (www / "blog").mkdir(parents=True)
        links = "".join(f'<a href="{p}.html#top">{p}</a>' for p in pages if p not in ("index", "hidden"))
        for page, text in pages.items():
            (www / f"{page}.html").write_text(
                f'<meta\n name="description"\n content="About {page}" /><script>{name}</script>'
                f'<!-- SITE_HEADER_START -->{menu}{links}<!-- SITE_HEADER_END --><p class="{name}">{text}</p>'
                '<a href="https://example.com/x.html">out</a>', encoding="utf-8")
        if key:
            (www / f"{KEY}.txt").write_text(KEY)
        return www

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = indexnow.main([str(a) for a in args])
        return code, out.getvalue()

    def test_only_pages_whose_words_changed(self):
        old = self.site("old", index="Hi", faq="Q", gone="G")
        new = self.site("new", index="Hi", faq="Q and A", more="M", menu="Other menu")
        self.assertEqual(indexnow.changed(new, old), [f"{SITE}/faq.html", f"{SITE}/gone.html", f"{SITE}/more.html"])

    def test_everything_the_first_time_but_no_unlinked_page(self):
        old = self.site("old", key=False, index="Hi", faq="Q")
        new = self.site("new", index="Hi", faq="Q", hidden="H")
        self.assertEqual(indexnow.changed(new, old), [f"{SITE}/", f"{SITE}/faq.html"])
        self.assertEqual(indexnow.changed(new, None), [f"{SITE}/", f"{SITE}/faq.html"])

    def test_what_is_sent(self):
        new = self.site("new", index="Hi", faq="Q")
        answer = mock.MagicMock()
        answer.__enter__.return_value.status = 202
        with mock.patch.object(indexnow, "wait_until_live", return_value=True), \
                mock.patch.object(indexnow.urllib.request, "urlopen", return_value=answer) as sent:
            code, out = self.run_main(new)
        self.assertEqual(code, 0)
        self.assertIn("answer 202", out)
        request = sent.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.indexnow.org/indexnow")
        self.assertEqual(json.loads(request.data), {
            "host": "www.kng-consulting.com", "key": KEY, "keyLocation": f"{SITE}/{KEY}.txt",
            "urlList": [f"{SITE}/", f"{SITE}/faq.html"]})

    def test_nothing_sent_without_a_key_a_change_or_a_live_site(self):
        new = self.site("new", index="Hi")
        same = self.site("same", index="Hi")
        no_key = self.site("no_key", key=False, index="Hi")
        with mock.patch.object(indexnow, "announce") as sent, \
                mock.patch.object(indexnow, "wait_until_live", return_value=False):
            self.assertEqual(self.run_main(new, same)[0], 0)
            self.assertEqual(self.run_main(no_key, new)[0], 0)
            self.assertEqual(self.run_main(new, "--dry-run")[0], 0)
            self.assertEqual(self.run_main(new)[0], 1)
            sent.assert_not_called()

    def test_waits_for_the_key_and_the_new_words(self):
        page = "<p>New</p>"
        answers = iter(["<p>home</p>", KEY, "<p>Old</p>", KEY, page])
        with mock.patch.object(indexnow, "fetch", side_effect=lambda url: next(answers)):
            self.assertTrue(indexnow.wait_until_live(KEY, f"{SITE}/", "New", pause=0))
        with mock.patch.object(indexnow, "fetch", return_value=""):
            self.assertFalse(indexnow.wait_until_live(KEY, f"{SITE}/", "New", tries=3, pause=0))

    def test_the_real_site(self):
        www = ROOT / "www"
        key = indexnow.find_key(www)
        self.assertEqual((www / f"{key}.txt").read_text(), key)
        pages = indexnow.public_pages(www)
        for name in ("", "fun.html", "pricing.html", "blog/index.html", "findcache-maps.html"):
            self.assertIn(f"{SITE}/{name}", pages)
        for name in ("activate.html", "beta-testing.html"):
            self.assertNotIn(f"{SITE}/{name}", pages)

    def test_the_sitemap_lists_the_public_pages(self):
        import build_blog

        new = self.site("new", index="Hi", faq="Q", hidden="H")
        self.assertEqual(build_blog.render_sitemap(new), 2)
        for www in (new, ROOT / "www"):
            tree = ElementTree.parse(www / "sitemap.xml")
            listed = [e.text for e in tree.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
            self.assertEqual(listed, sorted(indexnow.public_pages(www)))
        self.assertIn(f"Sitemap: {SITE}/sitemap.xml", (ROOT / "www" / "robots.txt").read_text())


if __name__ == "__main__":
    unittest.main()
