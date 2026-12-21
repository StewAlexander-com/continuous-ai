"""Read local publications, mail bodies and images without fetching resources."""
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from pathlib import PurePosixPath
import posixpath
import re
import shutil
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

import article_dates


class VisibleHTML(HTMLParser):
    """Extract visible text in source order. Do not load links or run script."""
    ignore = {"head", "style", "script", "template", "noscript", "svg", "iframe", "object"}
    boundaries = {"div", "p", "br", "hr", "section", "article", "li", "ul", "ol", "pre",
                  "blockquote", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "header", "footer"}

    def __init__(self, dates=None):
        self.dates = dates
        super().__init__()
        self.hidden = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        # Metadata is never part of the visible extraction or quote evidence.
        if self.dates is not None and len(self.dates) < 16 and tag in ("meta", "time"):
            fields = dict(attrs)
            prop = fields.get("property") or fields.get("itemprop") or fields.get("name") or ""
            kind = {"article:published_time": "published", "datepublished": "published",
                    "article:modified_time": "updated", "datemodified": "updated"}.get(prop.lower())
            value = fields.get("datetime") or fields.get("content") or ""
            if kind and (day := article_dates.parse(value[:64])):
                self.dates.append((kind, day.isoformat()))
        if tag in self.ignore:
            self.hidden.append(tag)
        elif not self.hidden and tag in self.boundaries:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
        elif tag in self.boundaries:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append("\t")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def html_paragraphs(raw, prefix="HTML", dates=None):
    if isinstance(raw, bytes):
        encoding = re.search(br'(?i)(?:charset|encoding)\s*=\s*["\x27]?([a-z0-9_-]+)', raw[:2048])
        try:
            raw = raw.decode(encoding[1].decode() if encoding else "utf-8-sig")
        except (LookupError, UnicodeError):
            raw = raw.decode("cp1252", errors="replace")
    parser = VisibleHTML(dates)
    parser.feed(raw)
    parser.close()
    lines = (" ".join(s.split()) for s in "".join(parser.parts).splitlines())
    for i, line in enumerate(filter(None, lines), 1):
        yield f"{prefix}, paragraph {i}", line


def epub(path, progress):
    from defusedxml.ElementTree import fromstring
    with ZipFile(path) as z:
        container = fromstring(z.read("META-INF/container.xml"), forbid_dtd=True)
        opf = container.find(".//{*}rootfile").attrib["full-path"]
        package = fromstring(z.read(opf), forbid_dtd=True)
        files = {item.get("id"): item for item in package.findall("./{*}manifest/{*}item")}
        chapters = package.findall("./{*}spine/{*}itemref")
        seen = set()
        for index, entry in enumerate(chapters, 1):
            if progress:
                progress("Reading ebook", index-1, len(chapters), "chapters")
            item = files[entry.get("idref")]
            ref = urlsplit(item.attrib["href"])
            if ref.scheme or ref.netloc:
                raise ValueError("EPUB references a remote chapter. Only local content can be read.")
            member = posixpath.normpath(posixpath.join(str(PurePosixPath(opf).parent), unquote(ref.path)))
            if member in seen:
                continue
            seen.add(member)
            if item.get("media-type") in ("application/xhtml+xml", "text/html"):
                yield from html_paragraphs(z.read(member), f"chapter {index}")
            else:
                raise ValueError(f"EPUB chapter {index} has no supported text representation.")
            if progress:
                progress("Reading ebook", index, len(chapters), "chapters")


def rich_text(data):
    from striprtf.striprtf import rtf_to_text
    if not data.lstrip().startswith(b"{\\rtf"):
        raise ValueError("This file does not contain readable RTF.")
    return rtf_to_text(data.decode("latin-1"), errors="replace")


def lines(text, label):
    for i, line in enumerate(text.splitlines(), 1):
        yield f"{label}, line {i}", line


def mail(path):
    """Select one preferred body. Exclude nested messages and attachments."""
    if path.suffix.lower() == ".eml":
        with path.open("rb") as f:
            msg = BytesParser(policy=policy.default).parse(f)
        for field in ("Subject", "From", "To", "Date"):
            if msg[field]:
                yield "header " + field, str(msg[field])
        body = msg.get_body(preferencelist=("plain", "html"))
        if body is None:
            raise ValueError("This message has no readable email body.")
        if body.get_content_type() == "text/html":
            yield from html_paragraphs(body.get_content(), "email body")
        else:
            yield from lines(body.get_content(), "email body")
        return

    import olefile
    with olefile.OleFileIO(str(path)) as msg:
        def stream(prop):
            name = "__substg1.0_" + prop
            return msg.openstream(name).read() if msg.exists(name) else b""

        def field(code):
            wide = stream(code+"001F")
            return (wide.decode("utf-16-le", errors="replace") if wide else
                    stream(code+"001E").decode("cp1252", errors="replace")).strip("\x00")

        for prop, label in (("0037", "Subject"), ("0C1A", "From"), ("0E04", "To")):
            value = field(prop)
            if value:
                yield "header " + label, value
        plain = field("1000")
        if plain.strip():
            yield from lines(plain, "email body")
        elif (html := stream("10130102") or field("1013")):
            yield from html_paragraphs(html, "email body")
        elif (rtf := stream("10090102")):
            from compressed_rtf import decompress
            if int.from_bytes(rtf[4:8], "little") > 64 * 1024**2:
                raise ValueError("This MSG body is too large to unpack.")
            yield from lines(rich_text(decompress(rtf)), "email body")
        else:
            raise ValueError("No readable MSG body. Export the message as EML.")


def image_text(path, progress):
    from PIL import Image, ImageOps
    import pytesseract
    if not shutil.which("tesseract"):
        raise ValueError("Text recognition needs local Tesseract. Install it and restart Aida.")
    with Image.open(path) as img:
        if img.format not in {"PNG", "JPEG", "TIFF"}:
            raise ValueError("Expected a PNG, JPEG or TIFF image.")
        count = getattr(img, "n_frames", 1)
        for i in range(count):
            if progress:
                progress("Recognizing image text", i, count, "frames")
            img.seek(i)
            if img.width * img.height > 60_000_000:
                raise ValueError("Image too large for OCR. Split it into smaller images.")
            with ImageOps.exif_transpose(img) as frame:
                text = pytesseract.image_to_string(frame, timeout=120)
            yield f"frame {i+1}", text
            if progress:
                progress("Recognizing image text", i+1, count, "frames")
