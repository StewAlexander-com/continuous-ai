"""Exercise raw extraction and the location-aware memory channel using generated files."""
from email.message import EmailMessage
import gzip
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

import attachment_formats
import document_memory
import document_review
import filereader
import local_ui
import source_quality

FACT = "Westmere recorded 637 bus departures in April."


class Formats(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def read(self, name, data=None, progress=None):
        path = self.root / name
        if data is not None:
            path.write_bytes(data if isinstance(data, bytes) else data.encode())
        sources = []
        ok, label, text = filereader.load_file(str(path), sources=sources, progress=progress)
        self.assertTrue(ok, label)
        self.assertEqual(label, name)
        source, = sources
        self.assertEqual(source.name, name)
        self.assertTrue(source_quality.inspect(source)["edition"])
        return text, list(document_memory.passages(source))

    def test_linux_text_review_and_safe_memory(self):
        cases = {
            "config.YML": (f"city:\n  activity: {FACT}\n  password: hidden", "YAML 1, line 2, city.activity"),
            "config.yaml": (f"---\nsite:\n  - name: {FACT}\n---\nsecret: hidden", "site/0.name"),
            "data.xml": (f"<city><reports>{FACT}</reports><password>hidden</password></city>", "/city/reports"),
            "server.json": ('{"note":"'+FACT+'", "token":"hidden"}', "JSON field note"),
            "service.jsonl": ('{"token":"hidden"}\n{"event":"'+FACT+'"}', "line 2, JSON field event"),
            "audit.ndjson": ('{"event":"'+FACT+'"}', "line 1"),
            "config.toml": (f'[city]\nnote = "{FACT}"', "TOML field city.note"),
            "a.ini": (f"[Station]\nnote={FACT}\npassword=hidden", "line 2"),
            "notes.md": (f"# Heading\n{FACT}", "line 2"),
            "a.tsv": ("stop\tdepartures\nWestmere\t637", "row 2"),
            "syslog": (f"[INFO] daemon[113]: {FACT}", "line 1"),
            "kern.log.1": (f"[2024-01-01 12:00] {FACT}", "line 1"),
            "syslog.2.gz": (gzip.compress(FACT.encode()), "line 1"),
            "old.log": (FACT.encode("utf-16"), "line 1"),
            "unicode.txt": ("東京のバスは637回出発しました。", "line 1"),
        }
        for name, (content, location) in cases.items():
            with self.subTest(name=name):
                self.assertIn(attachment_formats.suffix(name), local_ui._FORMATS)
                text, choices = self.read(name, content)
                self.assertIn("637", text)
                self.assertTrue(any(location in loc and "637" in line for loc, line in choices), choices)
                self.assertNotIn("hidden", str(choices))
        for name, data in (("bad.yml", "test: !!python/object/apply:os.system ['echo no']"),
                           ("bad.xml", '<!DOCTYPE doc [<!ENTITY x SYSTEM "file:///missing">]><doc>&x;</doc>')):
            src = document_memory.Source(name, data)
            if name.endswith(".xml"):
                from defusedxml.common import DTDForbidden
                with self.assertRaises(DTDForbidden):
                    list(document_memory.passages(src))
            else:
                with patch("os.system") as run:
                    list(document_memory.passages(src))
                    run.assert_not_called()

    def test_selection_converges_for_long_unicode_records(self):
        records = [str(i) + "𠀀" * 359 for i in range(4)]
        source = document_memory.Source("unicode.log", "\n".join(records))
        choose = Mock(side_effect=["[1,2]", "[1]", "[1,2]"])
        retained, skipped = document_memory.select(source, choose, 2048)
        self.assertEqual(skipped, 0)
        self.assertEqual([value for _, value in retained], records[:2])

    def test_tables_notes_and_cancellation(self):
        import openpyxl
        from pptx import Presentation
        from pptx.util import Inches
        book = openpyxl.Workbook()
        book.active.title = "Routes"
        book.active.append(["Stop", "Trips"])
        book.active.append(["Westmere", 637])
        book.active.append(["Other", "=SUM(B2:B2)"])
        book.create_sheet("Notes").append([FACT])
        sheet = book.create_sheet("Headerless")
        sheet.append(["Westmere", 100])
        sheet.append(["Lakeside", "Unavailable"])
        sheet.append(["Hilltop", 223])
        book.save(self.root/"city.xlsx")
        events = []
        text, choices = self.read("city.xlsx", progress=lambda *a: events.append(a))
        self.assertIn(("Routes!A2:B2", "A2 Stop=Westmere | B2 Trips=637"), choices)
        self.assertIn(("Notes!A1", "A1=" + FACT), choices)
        self.assertIn("=SUM", text)
        self.assertNotIn("=SUM", str(choices))
        self.assertIn(("Headerless!A3:B3", "A3=Hilltop | B3=223"), choices)
        self.assertIn(("Reading workbook", 3, 3, "sheets"), events)
        with self.assertRaises(document_review.Cancelled):
            self.read("city.xlsx", progress=Mock(side_effect=document_review.Cancelled))
        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_textbox(0,0, Inches(5), Inches(1)).text = "Schedule overview"
        slide.shapes.add_table(1,1,0,0,Inches(4),Inches(1)).table.cell(0,0).text = "Route survey"
        slide.notes_slide.notes_text_frame.text = FACT
        deck.save(self.root/"city.pptx")
        text, choices = self.read("city.pptx")
        self.assertIn("Schedule overview", text)
        self.assertIn("Route survey", text)
        self.assertIn(("slide 1, speaker notes", FACT), choices)

    def test_html_mail_rtf_and_book_spine_order(self):
        html = f'<html><style>hidden</style><p>{FACT}</p><script>hidden</script></html>'
        text, choices = self.read("page.htm", html)
        self.assertNotIn("hidden", text)
        self.assertIn(("HTML, paragraph 1", FACT), choices)
        self.assertIn(FACT, self.read("note.rtf",r"{\rtf1\ansi " + FACT + "}")[0])
        message = EmailMessage()
        message["Subject"] = "Transit report"
        message.set_content(FACT)
        message.add_alternative(html, subtype="html")
        message.add_attachment(b"hidden",maintype="text",subtype="plain",filename="hidden.txt")
        text, choices = self.read("mail.eml",message.as_bytes())
        self.assertEqual(text.count(FACT), 1)
        self.assertIn(("email body, line 1", FACT), choices)
        self.assertNotIn("hidden", text)
        with ZipFile(self.root/"book.epub","w") as z:
            z.writestr("META-INF/container.xml",'<container><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>')
            z.writestr("OPS/book.opf",'<package><manifest><item id="a" href="a.xhtml" media-type="application/xhtml+xml"/>'
                       '<item id="b" href="b.xhtml" media-type="application/xhtml+xml"/></manifest>'
                       '<spine><itemref idref="b"/><itemref idref="a"/></spine></package>')
            z.writestr("OPS/a.xhtml", html)
            z.writestr("OPS/b.xhtml", "<p>Opening chapter</p>")
        text, choices = self.read("book.epub")
        self.assertLess(text.index("Opening chapter"), text.index(FACT))
        self.assertIn(("chapter 2, paragraph 1", FACT), choices)

    def test_open_document_readers(self):
        namespaces = ' '.join(f'xmlns:{n}="urn:oasis:names:tc:opendocument:xmlns:{n}:1.0"' for n in
                              ('office','text','drawing','table','presentation'))
        para = f"<text:p>{FACT}</text:p>"
        cases = {"odt": (para,"paragraph 1"),
                 "odp": (f"<drawing:page><presentation:notes>{para}</presentation:notes></drawing:page>",
                         "slide 1, speaker notes"),
                 "ods": ('<table:table table:name="Routes"><table:table-row><table:table-cell>'+para+
                         '</table:table-cell></table:table-row></table:table>', "Routes!A1")}
        for ext,(part,location) in cases.items():
            with self.subTest(ext=ext):
                name = "test."+ext
                with ZipFile(self.root/name,"w") as z:
                    z.writestr("content.xml", f'<office:body {namespaces}>{part}</office:body>')
                text, choices = self.read(name)
                self.assertIn(FACT, text)
                self.assertEqual(choices[0][0], location)

    def test_multiframe_ocr_and_archive_limits(self):
        from PIL import Image
        page = Image.new("RGB", (50, 40), "white")
        page.save(self.root/"scan.tif", save_all=True, append_images=[page])
        with patch("publication_readers.shutil.which",return_value="tesseract"), \
             patch("pytesseract.image_to_string", side_effect=["",FACT]) as ocr:
            text, choices = self.read("scan.tif")
        self.assertIn(("frame 2", FACT), choices)
        self.assertEqual(ocr.call_count, 2)
        self.assertIn("1 frame(s)", text)
        path = self.root/"large.ods"
        with ZipFile(path,"w") as z:
            z.writestr("content.xml","data")
        with patch("document_extract.MAX_UNPACKED",1):
            ok, error, _ = filereader.load_file(str(path))
        self.assertFalse(ok)
        self.assertIn("expands",error)

    def test_iwork_text_objects_and_numbers(self):
        from numbers_parser import Document
        from numbers_parser.generated.TSPArchiveMessages_pb2 import ArchiveInfo
        from numbers_parser.generated.TSWPArchives_pb2 import StorageArchive
        from google.protobuf.internal.encoder import _VarintBytes
        from cramjam import snappy
        data = StorageArchive(kind=StorageArchive.BODY,text=[FACT]).SerializeToString()
        info = ArchiveInfo(identifier=73)
        info.message_infos.add(type=2001,length=len(data))
        header = info.SerializeToString()
        chunk = bytes(snappy.compress_raw(_VarintBytes(len(header))+header+data))
        for ext in ("pages","key"):
            with ZipFile(self.root/("example."+ext),"w") as z:
                z.writestr("Index/Document.iwa",b"\x00"+
                           len(chunk).to_bytes(3,"little")+chunk)
            text, choices = self.read("example."+ext)
            self.assertIn("Partial", text)
            self.assertIn(("Document, text object 73",FACT),choices)
        doc = Document()
        doc.sheets[0].tables[0].write(0,0,FACT)
        doc.save(self.root/"sheet.numbers")
        # Keep a reference so garbage collection cannot hide an open upload.
        opened = Document(self.root/"sheet.numbers")
        with patch("numbers_parser.Document", return_value=opened):
            self.assertIn(FACT, self.read("sheet.numbers")[0])
        self.assertIsNone(opened._model.objects._iwork._zipf.fp)
        (self.root/"sheet.numbers").unlink()


if __name__ == "__main__":
    unittest.main()
