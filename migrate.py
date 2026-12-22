"""Offline WordPress WXR to Astro content staging; never contacts the source."""
from __future__ import annotations
import argparse
import html
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import tempfile
import unicodedata
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

WP = "http://wordpress.org/export/1.2/"
CONTENT = "http://purl.org/rss/1.0/modules/content/"
MAX_BYTES = 20 * 1024 * 1024
ALLOWED = set("p h1 h2 h3 h4 h5 h6 ul ol li blockquote pre code em strong b i a img figure figcaption table thead tbody tr th td br hr div span".split())
VOID = {"img", "br", "hr"}
DROP = {"script", "style", "iframe", "object", "embed", "svg", "math", "template"}

def safe_url(value: str) -> bool:
    if not value or any(ord(c) < 33 for c in value) or "\\" in value:
        return False
    try:
        u = urlsplit(value)
        return (u.scheme in {"http", "https"} and bool(u.hostname) and not u.username and not u.password) or (
            not u.scheme and not u.netloc and not value.startswith("//"))
    except ValueError:
        return False

class CleanHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.output = []
        self.stack = []
        self.suppressed = []
        self.media = set()

    def handle_starttag(self, tag, attrs):
        if self.suppressed or tag in DROP:
            if tag not in VOID and tag != "embed":
                self.suppressed.append(tag)
            return
        if tag not in ALLOWED:
            return
        selected = []
        for key, value in dict(attrs).items():
            if value is None:
                continue
            if (tag, key) in {("img", "src"), ("a", "href")}:
                if not safe_url(value):
                    continue
                if tag == "img":
                    self.media.add(value)
            elif not (tag == "img" and key in {"alt", "title"} or tag == "a" and key == "title"):
                continue
            selected.append(f' {key}="{html.escape(value, quote=True)}"')
        self.output.append("<" + tag + "".join(selected) + ">")
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if self.suppressed:
            if tag == self.suppressed[-1]:
                self.suppressed.pop()
            return
        if tag in self.stack:
            while self.stack:
                end = self.stack.pop()
                self.output.append(f"</{end}>")
                if end == tag:
                    break

    def handle_data(self, data):
        if not self.suppressed:
            self.output.append(html.escape(data))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def result(self):
        self.close()
        return "".join(self.output + [f"</{t}>" for t in reversed(self.stack)])

def slugify(value):
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", value).strip("-")[:90] or "entry"

def text(node, key, default=""):
    return node.findtext(key, default=default) or default

def migrate(source: Path, output: Path):
    with source.open("rb") as handle:
        payload = handle.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("WXR exceeds 20 MiB")
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)\b", payload.replace(b"\x00", b""), re.I):
        raise ValueError("DTD and entity declarations are not supported")
    root = ET.fromstring(payload)
    channel = root.find("channel")
    if channel is None:
        raise ValueError("Expected a WordPress RSS channel")
    records, redirects, assets, skipped, used = [], [], set(), [], set()
    for item in channel.findall("item"):
        kind = text(item, f"{{{WP}}}post_type")
        status = text(item, f"{{{WP}}}status")
        ident = text(item, f"{{{WP}}}post_id")
        if kind == "attachment":
            # Inventory only; no files downloaded.
            url = text(item, f"{{{WP}}}attachment_url")
            if safe_url(url):
                assets.add(url)
            continue
        if kind in {"post", "page"} and text(item, f"{{{WP}}}post_password"):
            skipped.append({"id": ident, "type": kind, "status": "password-protected"})
            continue
        if kind not in {"post", "page"} or status != "publish":
            skipped.append({"id": ident, "type": kind, "status": status})
            continue
        title = text(item, "title", "Untitled")
        original_slug = text(item, f"{{{WP}}}post_name")
        stem = slugify(original_slug or title)
        slug, index = stem, 2
        while slug in used:
            slug = f"{stem}-{index}"
            index += 1
        used.add(slug)
        sanitizer = CleanHTML()
        sanitizer.feed(text(item, f"{{{CONTENT}}}encoded"))
        body = sanitizer.result()
        assets.update(sanitizer.media)
        original = text(item, "link")
        record = {"id": slug, "title": title, "type": kind, "date": text(item, f"{{{WP}}}post_date"),
                  "sourceId": ident, "html": body, "categories": sorted({n.text for n in item.findall("category") if n.text})}
        records.append(record)
        if safe_url(original):
            redirects.append({"from": original, "to": f"/articles/{slug}/"})
    report = {"published": len(records), "skipped": skipped, "mediaReferences": sorted(assets),
              "redirects": redirects, "limitations": ["No binary media copied", "No theme/plugin reconstruction", "Manual layout and link review required"]}
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError("Output already exists; choose a fresh directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as staging:
        stage = Path(staging) / "export"
        stage.mkdir()
        for name, data in (("entries.json", records), ("migration-report.json", report)):
            (stage / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        stage.rename(output)
    return report

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wxr", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        report = migrate(args.wxr, args.output)
    except (OSError, ValueError, ET.ParseError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()
