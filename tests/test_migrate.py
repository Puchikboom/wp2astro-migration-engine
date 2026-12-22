import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from migrate import migrate, CleanHTML, safe_url

HEAD = '<rss version="2.0" xmlns:wp="http://wordpress.org/export/1.2/" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>'
def item(id, slug, status="publish", body="<p>Hello</p>"):
    return f'<item><title>Café</title><link>https://example.test/{slug}</link><wp:post_id>{id}</wp:post_id><wp:post_name>{slug}</wp:post_name><wp:post_type>post</wp:post_type><wp:status>{status}</wp:status><content:encoded><![CDATA[{body}]]></content:encoded></item>'

class MigrateTests(unittest.TestCase):
    def run_export(self, root, data):
        src = root / "export.xml"
        src.write_text(data)
        return migrate(src, root / "out")

    def test_collision_unicode_drafts_and_report(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            report = self.run_export(root, HEAD + item(1,"café") + item(2,"cafe") + item(3,"draft","draft")+"</channel></rss>")
            rows = json.loads((root/"out/entries.json").read_text())
            self.assertEqual([r["id"] for r in rows], ["cafe","cafe-2"])
            self.assertEqual(report["published"],2)
            self.assertEqual(report["skipped"][0]["id"],"3")
            self.assertEqual(report["redirects"][1]["to"],"/articles/cafe-2/")

    def test_sanitization_and_inventory(self):
        parser = CleanHTML()
        parser.feed('<p onclick="bad()">Safe<script>alert(1)</script><img src="/media/a.jpg" onerror="bad()"><a href="javascript:bad()">link</a><iframe>bad</iframe></p>')
        self.assertEqual(parser.result(), '<p>Safe<img src="/media/a.jpg"><a>link</a></p>')
        self.assertEqual(parser.media,{"/media/a.jpg"})

    def test_reject_dtd(self):
        with TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError, "DTD"):
                self.run_export(Path(d),'<!DOCTYPE rss [<!ENTITY x "x">]><rss/>')

    def test_no_overwrite(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            self.run_export(root,HEAD+"</channel></rss>")
            with self.assertRaises(FileExistsError):
                self.run_export(root,HEAD+"</channel></rss>")

    def test_safe_link(self):
        for url in ("javascript:alert(1)","//other.test","https://u:p@example.test","https://x.test/ bad"):
            self.assertFalse(safe_url(url))
        self.assertTrue(safe_url("#about"))
        self.assertTrue(safe_url("https://example.test/path"))

    def test_password_protected_content_never_exported(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            entry=item(4,"private",body="private fixture").replace("</item>","<wp:post_password>synthetic</wp:post_password></item>")
            report=self.run_export(root,HEAD+entry+"</channel></rss>")
            self.assertEqual(report["published"],0)
            self.assertEqual(report["skipped"][0]["status"],"password-protected")
            self.assertNotIn("private fixture",(root/"out/entries.json").read_text())
            self.assertNotIn("synthetic",(root/"out/migration-report.json").read_text())
