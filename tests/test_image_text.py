import unittest
from html.parser import HTMLParser
from pathlib import Path

WWW = Path(__file__).resolve().parent.parent / "www"


class ImageTextTests(unittest.TestCase):
    def test_every_image_has_a_text(self):
        without = []

        class Images(HTMLParser):
            def handle_starttag(self, tag, attrs):
                if tag == "img" and not (dict(attrs).get("alt") or "").strip():
                    without.append(f"{path.name}:{self.getpos()[0]}")

        for path in WWW.rglob("*.html"):
            Images().feed(path.read_text(encoding="utf-8"))
        self.assertEqual(without, [])


if __name__ == "__main__":
    unittest.main()
