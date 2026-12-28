"""Exercise the publication boundary with synthetic data and offline model doubles."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import document_quotes as quotes
from document_memory import Source
from document_review import Document
from pdfreader import PdfDocument

FACT = "About 6 in 10 positive readings were confirmed signals."
MISS = "The report states “6/10 false positives.” The report is invalid."


class Matching(unittest.TestCase):
    def setUp(self):
        self.pdf = PdfDocument("report.pdf", 2, ("Cover", FACT))

    def test_inversion_and_all_quoted_spans(self):
        for text in (MISS, 'The report says "6/10 false positives".',
                     "The report says ‘6/10 false positives’.",
                     "The PDF says '6/10 false positives'.", "The paper states «6/10 false positives».",
                     "The document says `6/10 false positives`.", "> 6/10 false positives",
                     'You wrote "wrong".', 'The report says, for example, "wrong".',
                     f"“{FACT}” and “6/10 false positives”"):
            with self.subTest(text=text):
                reply, receipt = quotes.check(text, (self.pdf,))
                self.assertIn("Quote not found in source", reply)
                self.assertNotIn("invalid", reply)
                self.assertNotIn("6/10", reply)
                self.assertIn("I wrote:", receipt)
                self.assertIn("To verify", receipt)
        self.assertIn("2", receipt)

    def test_word_boundaries_quantities_negations_and_denominators(self):
        source = Source("metrics.txt", "The change was 0.4%. Only 6/10 readings met the limit. "
                        "This observation does not indicate a validated cause.")
        for value in ("4%", "0.4", "0.5%", "7/10", "6/100", "0.4% of all", "read",
                      "This observation does indicate a validated cause."):
            with self.subTest(value=value):
                self.assertIn("withheld", quotes.check(f'The text says "{value}".', [source])[0])

    def test_numeric_spacing_and_leading_decimal(self):
        source = Source("numbers.txt", "Reported .4 % and 6 / 10.")
        self.assertIn("2 matched", quotes.check('"0.4%" and "6/10"', [source])[1])
        for value in ("4%", "10", "6"):
            self.assertIn("withheld", quotes.check(f'"{value}"', [source])[0])

    def test_layout_typography_and_contractions(self):
        source = PdfDocument("brief.pdf", 1, ("It isn’t a fact. About 6 in\n10 positive read-\nings "
                                            "were conﬁrmed signals.",))
        answer = "It says “It isn't a fact” and " + '"' + FACT + '"'
        result, notice = quotes.check(answer, [source])
        self.assertEqual(result, answer)
        self.assertIn("2 matched", notice)
        self.assertIn("p. 1", notice)
        self.assertIn("1 matched", quotes.check("> About 6 in 10 positive\n> readings were confirmed signals.", [source])[1])

    def test_ocr_confusions_are_narrow_and_disclosed(self):
        scanned = PdfDocument("scan.pdf", 1, (FACT.replace("confirmed", "confirrned"),), ocr=True)
        reply, notice = quotes.check(f'"{FACT}"', [scanned])
        self.assertIn("approximate OCR", notice)
        self.assertIn(FACT, reply)
        for edit in ("6 in 11", "7 in 10"):
            self.assertIn("withheld", quotes.check('"' + FACT.replace("6 in 10", edit) + '"', [scanned])[0])
        self.assertIn("withheld", quotes.check(f'"{FACT}"', [Source("short.txt", scanned.pages[0])])[0])

    def test_page_and_file_scope(self):
        for answer in (f'Page 1 says "{FACT}"', f'"{FACT}" (p. 1)',
                       f'other.pdf claims "{FACT}"'):
            result, _ = quotes.check(answer, [self.pdf, PdfDocument("other.pdf", 1, ("Unrelated",))])
            self.assertIn("withheld", result)
        result, note = quotes.check(f'Page 2 says "{FACT}"', [self.pdf])
        self.assertIn(FACT, result)
        self.assertIn("p. 2", note)
        self.assertIn("withheld", quotes.check('"Cover About 6"', [self.pdf])[0])

    def test_raw_blocks_plain_text_and_chunk_boundaries(self):
        sources = [Source("notes.docx", blocks=(("paragraph 3", FACT),)),
                   Source("log.txt", "x"*65520 + " " + FACT),
                   Source("data.csv", "heading\n" + FACT)]
        for source in sources:
            self.assertIn(FACT, quotes.check(f'"{FACT}"', [source])[0])
        self.assertIn("withheld", quotes.check('The document says "paragraph 3"', sources)[0])

    def test_no_quotes_no_endorsement_and_resource_limits(self):
        for answer in ("A paraphrase only.", "Try my example: “a hypothetical value”",
                       "It isn't the reader's job.", "A command like `ls` can help."):
            result, receipt = quotes.check(answer, [self.pdf])
            self.assertEqual(result, answer)
            self.assertIn("No direct source", receipt)
        for oversized in ('"Cover" ' * 65, '"' + 'a'*4097 + '"'):
            self.assertIn("withheld", quotes.check(oversized, [self.pdf])[0])


REVIEW = f"""## Summary
The report covers one screening method.

The report states "6/10 false positives" (p. 2), so its method fails.

- It says “{FACT}” (p. 2)
- It claims "About 6 in 10 negative readings were confirmed signals" and treats that as proof.
- The layout is clear and the tables are easy to scan.

Screening figures are easier to judge when the base rate is given alongside them.

## Verdict
The report is invalid. 2/10.

Overall, its numbers cannot be trusted."""


OWN = ("I won't weigh two points from my draft. They rested on quotations I couldn't find "
       "in the report, so I have no evidence for them and it would be unfair to argue either "
       "way. From a distance, the report is about how often a screening signal holds up, and "
       "any claim about its error rate is not backed by anything I could verify. "
       f"What I can stand behind: it says “{FACT}” (p. 2), and the layout is clear. "
       "I'm not rating the report, because a rating would lean on what I couldn't check.")


class GeneralThoughts(unittest.TestCase):
    def setUp(self):
        self.pdf = PdfDocument("report.pdf", 2, ("Cover", FACT))
        self.reply, self.receipt = quotes.check(REVIEW, (self.pdf,))

    def test_points_resting_on_unverified_quotes_and_the_verdict_are_left_out(self):
        self.assertIn("2 of 3 quotations", self.reply)
        self.assertIn("can't justifiably argue for or against", self.reply)
        for gone in ("6/10", "method fails", "negative readings", "as proof", "invalid", "2/10",
                     "cannot be trusted"):
            self.assertNotIn(gone, self.reply)
        self.assertIn("rests on quotation #1", self.reply)
        self.assertIn("rests on quotation #3", self.reply)
        self.assertEqual(self.reply.count("a conclusion I can't support"), 1)

    def test_what_stands_apart_is_kept_as_general_thoughts(self):
        self.assertIn("general thoughts, not a judgment of the document", self.reply)
        for kept in ("## Summary", "covers one screening method", FACT, "layout is clear",
                     "base rate"):
            self.assertIn(kept, self.reply)

    def test_receipt_names_each_wording_and_where_to_look(self):
        self.assertIn("Could not match #1 (cited p. 2), #3. 1 of 3 matched.", self.receipt)
        self.assertIn("#1 · cited p. 2 · I wrote: 6/10 false positives", self.receipt)
        self.assertIn("#3 · I wrote: About 6 in 10 negative readings were confirmed signals", self.receipt)
        self.assertIn("Closest text (p. 2): “" + FACT, self.receipt)
        self.assertIn("To verify", self.receipt)

    def test_a_page_cited_in_the_previous_item_does_not_scope_the_next(self):
        answer = f'- It says "Cover" (p. 1)\n- It says "{FACT}"'
        self.assertIn("2 matched", quotes.check(answer, (self.pdf,))[1])

    def test_nothing_apart_and_checker_limits_still_withhold_everything(self):
        reply, _ = quotes.check(MISS, (self.pdf,))
        self.assertIn("withheld my draft and its verdict", reply)
        self.assertNotIn("general thoughts", reply)
        self.assertEqual(quotes.check('"Cover" ' * 65, (self.pdf,))[1], "Quote check · Incomplete.")
        long = "\n".join(f'- Point {i} cites "missing words number {i}".' for i in range(20))
        self.assertIn("and 8 more", quotes.check(long + "\n\n" + "A general remark. " * 5, (self.pdf,))[1])


class OwnWords(unittest.TestCase):
    def setUp(self):
        self.pdf = PdfDocument("report.pdf", 2, ("Cover", FACT))

    def check(self, rewrite):
        seen, report = [], {}
        def generalize(redacted):
            seen.append(redacted)
            if isinstance(rewrite, Exception):
                raise rewrite
            return rewrite
        reply, receipt = quotes.check(REVIEW, (self.pdf,), generalize=generalize, report=report)
        return reply, receipt, seen, report

    def test_she_explains_in_her_own_words_and_the_receipt_is_unchanged(self):
        reply, receipt, seen, report = self.check(OWN)
        self.assertEqual(reply, "Quote not found in source · 2 of 3 quotations unverified.\n\n" + OWN)
        self.assertEqual(receipt, quotes.check(REVIEW, (self.pdf,))[1])
        self.assertEqual(report, {"mode": "own_words", "missing": 2, "quotes": 3})

    def test_she_is_never_shown_the_unverified_wording(self):
        _, _, seen, _ = self.check(OWN)
        self.assertEqual(len(seen), 1)
        self.assertIn("[unverified quotation #1]", seen[0])
        self.assertIn("[unverified quotation #3]", seen[0])
        self.assertIn(FACT, seen[0])
        for gone in ("6/10", "negative readings"):
            self.assertNotIn(gone, seen[0])

    def test_unsafe_or_missing_rewrites_fall_back_to_the_model_free_reply(self):
        plain = quotes.check(REVIEW, (self.pdf,))[0]
        cases = {"repeats unverified wording": OWN + " It did report 6/10 false positives.",
                 "unverified quotation": OWN + ' It says "all readings were wrong".',
                 "length": "No.", "unavailable": RuntimeError("model down")}
        for why, rewrite in cases.items():
            with self.subTest(why=why):
                reply, _, _, report = self.check(rewrite)
                self.assertEqual(reply, plain)
                self.assertEqual(report["fallback"], why)
        self.assertEqual(self.check("x" * 4001)[0], plain)

    def test_no_rewrite_is_asked_for_when_every_quotation_matches(self):
        called = []
        answer = f'It says "{FACT}" (p. 2).'
        self.assertEqual(quotes.check(answer, (self.pdf,), generalize=called.append)[0], answer)
        self.assertEqual(called, [])


class Publication(unittest.TestCase):
    def setUp(self):
        import mcm
        import session
        import storage

        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for key, value in (("_DB_PATH", self.tmp / "db"), ("_db", None), ("_connected_path", None)):
            self.enterContext(patch.object(storage, key, value))
        self.s = session.ThreadSession(mcm.MCM(), Mock(base_model="review"),
                                       live_deliberation_enabled=False, deliberation_enabled=False,
                                       chain_of_verification_enabled=False)
        self.s._submit_critic = Mock()
        self.s._log_event = Mock()
        self.s.llm = Mock()
        self.s.start()
        self.s.osmosis_promotion_budget = 0
        self.doc = Document("report.pdf", FACT)
        self.source = PdfDocument("report.pdf", 1, (FACT,))

    def ask(self, draft, **kwargs):
        self.s.llm.chat.return_value = {"message": {"content": draft}}
        return self.s.chat("Review the report", document=self.doc, sources=[self.source], **kwargs)

    def test_blocked_before_terminal_transcript_critic_and_followup(self):
        display = []
        reply = self.ask(MISS, on_token=display.append)
        self.assertEqual(reply, "".join(display))
        self.assertIn("Quote not found in source", reply)
        self.assertNotIn("invalid", reply)
        # The unverified wording is shown in the receipt, never stored.
        self.assertIn("I wrote: 6/10 false positives", reply)
        self.assertNotIn("6/10", self.s._messages[-1]["content"])
        self.assertNotIn("invalid", self.s._messages[-1]["content"])
        self.s._submit_critic.assert_not_called()
        self.assertIn("withheld", self.s.chat("What did the document say?"))
        self.assertIn("budget reached", reply)
        self.assertNotIn("Partial text", reply)

    def test_general_thoughts_are_shown_but_not_graded_or_stored_with_the_wording(self):
        self.source = PdfDocument("report.pdf", 2, ("Cover", FACT))
        reply = self.ask(REVIEW)
        self.assertIn("base rate", reply)
        self.assertIn("I wrote: About 6 in 10 negative readings", reply)
        stored = self.s._messages[-1]["content"]
        self.assertIn("base rate", stored)
        for gone in ("6/10", "negative readings", "invalid"):
            self.assertNotIn(gone, stored)
        self.s._submit_critic.assert_not_called()

    def test_her_own_words_are_shown_stored_and_logged_but_not_graded(self):
        self.source = PdfDocument("report.pdf", 2, ("Cover", FACT))
        def model(*, model, messages, **kwargs):
            own = messages[0]["content"] == quotes.GENERAL_PROMPT
            if own:
                self.assertNotIn("6/10", messages[1]["content"])
            return {"message": {"content": OWN if own else REVIEW}}
        self.s.llm.chat.side_effect = model
        reply = self.s.chat("Review the report", document=self.doc, sources=[self.source])
        self.assertIn("2 of 3 quotations unverified.\n\n" + OWN, reply)
        self.assertIn("I wrote: 6/10 false positives", reply)
        stored = self.s._messages[-1]["content"]
        self.assertTrue(stored.endswith(OWN))
        self.assertNotIn("6/10", stored)
        self.s._submit_critic.assert_not_called()
        self.s._log_event.assert_any_call("quote_check", {
            "thread_id": self.s.thread_id, "mode": "own_words", "missing": 2, "quotes": 3})

    def test_general_view_can_be_turned_off(self):
        self.source = PdfDocument("report.pdf", 2, ("Cover", FACT))
        self.s.quote_general_view_enabled = False
        reply = self.ask(REVIEW)
        self.assertIn("[Left out: rests on quotation #1", reply)
        self.assertEqual(self.s.llm.chat.call_count, 1)

    def test_summary_never_becomes_source_and_budget_does_not_disable_check(self):
        self.doc = Document("report.pdf", "notes\n"*3000 + FACT)
        self.s._review_section = Mock(return_value="6/10 false positives.")
        self.assertIn("withheld", self.ask(MISS))
        result = self.ask(f'The report says "{FACT}"')
        self.assertIn("1 matched", result)
        self.assertIn("condensed notes", result)
        self.assertIn("budget reached", result)
        self.assertNotIn("Partial text", result)

    def test_partial_text_and_memory_limits_are_independent(self):
        self.s.document_osmosis_enabled = False
        self.source = PdfDocument("report.pdf", 3, (FACT, ""))
        reply = self.ask(MISS)
        self.assertIn("Partial text", reply)
        self.assertIn("Some text was unavailable", reply)
        self.assertIn("disabled", reply)
        self.assertNotIn("budget reached", reply)

    def test_source_expires_with_attachment_turn(self):
        self.s._history_window_turns = 2
        self.ask(MISS)
        self.s.llm.chat.return_value = {"message": {"content": "Which document?"}}
        self.assertEqual(self.s.chat("What was the quote?"), "Which document?")
        self.assertIsNone(self.s._quote_context)

    def test_verification_rewrite_is_checked_before_any_output(self):
        tokens = []
        with patch("verify.should_buffer_for_cove", return_value=True), patch(
                "verify.revise_draft", return_value=(MISS, Mock())):
            reply = self.ask("Unpublished draft", on_token=tokens.append, progress=Mock())
        self.assertEqual(reply, "".join(tokens))
        self.assertNotIn("Unpublished", reply)
        self.assertNotIn("invalid", reply)
        self.assertIn("withheld", reply)

    def test_checker_failure_is_closed_and_normal_chat_is_unaffected(self):
        with patch("document_quotes.check", side_effect=RuntimeError("private data")):
            response = self.ask(MISS)
        self.assertIn("Verdict withheld", response)
        self.assertNotIn("private data", response)
        self.s.llm.chat.return_value = {"message": {"content": 'My suggestion is "blue".'}}
        self.assertEqual(self.s.chat("Choose a color"), 'My suggestion is "blue".')


if __name__ == "__main__":
    unittest.main()
