"""Complete extraction, automatic review and live job controls with no model dependency."""
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

import docx
import fitz
import httpx

import document_review as review
import filereader
import local_ui


class Review(unittest.TestCase):
    def test_consumes_every_character_and_reduces_many_sections(self):
        original = "first\n" + "Ω"*7000 + "\n" + "a,b,23\n"*8000 + "final observation"
        sections, events = [], []
        def complete(messages):
            question, task, text = messages[-1]["content"].split("\n",2)
            self.assertIn("observations", question)
            if task.startswith("Document section"):
                sections.append(text)
            return ("last fact" if "final observation" in text or "last fact" in text else "note") + " extra"*25
        block, status = review.review(review.Document("data.csv", original),
                                      "What observations?", 3000, complete, lambda *a:events.append(a))
        self.assertEqual("".join(sections), original)
        self.assertIn("last fact", block)
        self.assertNotIn(":more", block)
        self.assertIn(f"{len(original):,}", status)
        self.assertIn(("Reading text",len(original),len(original),"characters"), events)
        self.assertTrue(any(label.endswith("pass 2") for label,*_ in events))

    def test_short_input_goes_to_chat_verbatim_and_failures_are_visible(self):
        fn = Mock(return_value="")
        block, status = review.review(review.Document("tiny.txt", "abc"), "why?",4096,fn,Mock())
        self.assertIn("abc",block)
        fn.assert_not_called()
        with self.assertRaisesRegex(ValueError,"no notes"):
            review.review(review.Document("large.txt","x"*6000), "why?",4096,fn,Mock())

    def test_pdf_letter_spacing_and_side_by_side_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"columns.pdf"
            heading = "NO TOOL? USE THE BUILT-IN VIEW"
            command = "demo -c -n 1 --color=always"
            with fitz.open() as doc:
                page = doc.new_page()
                page.insert_text((30, 45), heading)
                # PDF character spacing, without literal spaces inside words.
                xref = page.get_contents()[-1]
                stream = doc.xref_stream(xref)
                doc.update_stream(xref, stream.replace(b"BT", b"BT 2.3 Tc"))
                page.insert_text((30, 65), command)
                page.insert_text((360, 45), "Other column")
                page.insert_text((360, 65), "A B C D E")
                self.assertIn("N O", page.get_text("text"))
                doc.save(path)
            sources = []
            ok, _, text = filereader.load_file(str(path), sources=sources)
            self.assertTrue(ok)
            self.assertFalse(sources[0].ocr)
            for body in (text, sources[0].pages[0]):
                self.assertIn(heading + "\n" + command, body)
                self.assertIn("Other column\nA B C D E", body)

    def test_short_technical_guide_with_typographic_punctuation_stays_verbatim(self):
        text = "Audit · verified — " + "x"*6500
        complete = Mock()
        block, status = review.review(review.Document("guide.pdf", text), "Review?", 8192, complete, Mock())
        self.assertIn(text, block)
        self.assertEqual(status, "")
        complete.assert_not_called()

    def test_default_extraction_reads_past_old_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"book.pdf"
            with fitz.open() as doc:
                for _ in range(500):
                    doc.new_page()
                doc.new_page().insert_text((30,40),"final PDF fact")
                doc.save(path)
            events = []
            ok, _, text = filereader.load_file(str(path), pdf_options={"pdf_ocr_enabled":False},
                                                progress=lambda *a: events.append(a))
            self.assertTrue(ok)
            self.assertIn("final PDF fact", text)
            self.assertEqual(events[-1][1:3], (501,501))
            path = Path(tmp)/"table.docx"
            doc = docx.Document()
            doc.add_paragraph("Document title")
            for i in range(501):
                doc.add_table(rows=1,cols=1).cell(0,0).text=f"Row number {i+1}"
            doc.save(path)
            ok, _, text = filereader.load_file(str(path))
            self.assertTrue(ok)
            self.assertIn("Row number 501", text)

    def test_total_time_and_last_update_are_independent(self):
        with patch("local_ui.time.monotonic", return_value=100) as now:
            job = local_ui.ReviewJob("data.csv")
            now.return_value = 379
            job.progress("Waiting for model")
            now.return_value = 414
            status = job.status()
            self.assertEqual((status["elapsed"], status["idle"]), (314, 35))
            job.progress("Writing reply", 12, 0, "draft characters")
            self.assertEqual(job.status()["idle"], 0)
            self.assertEqual(job.status()["elapsed"], 314)

    def test_background_status_stop_and_cleanup(self):
        app = local_ui.App({})
        started, release = threading.Event(), threading.Event()
        paths = []
        def wait(body, *, document_path, progress):
            paths.append(document_path)
            progress("Reading text", 5, 10, "characters")
            started.set()
            release.wait(15)
            progress("Reading text", 10, 10, "characters")
            raise AssertionError("stop was ignored")
        app.call = wait
        server, url = local_ui.make_server(app)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.addCleanup(release.set)
        origin,key = url.split("/#")
        with httpx.Client(base_url=origin,trust_env=False,headers={"Origin":origin,"X-Aida":key}) as client:
            payload=json.dumps(dict(filename="text.txt",text="summarize")).encode()+b"\n"+b"x"*6_000_000
            response=client.post("/document",content=payload)
            self.assertEqual(response.status_code,202)
            ticket=response.json()["data"]["id"]
            self.assertTrue(started.wait(2))
            def status(action="review-status"):
                return client.post("/api",json=dict(action=action,id=ticket)).json()["data"]
            self.assertEqual(status()["completed"],5)
            self.assertEqual(client.post("/api",json={"action":"finish"}).status_code,409)
            self.assertTrue(status("review-stop")["stopping"])
            release.set()
            deadline=time.monotonic()+5
            while not (result:=status())["done"]:
                self.assertLess(time.monotonic(),deadline)
            self.assertIn("stopped",result["error"])
            self.assertFalse(paths[0].exists())
            self.assertFalse(app.guard.locked())


if __name__=="__main__":
    unittest.main()
