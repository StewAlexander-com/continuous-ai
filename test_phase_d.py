"""Synthetic offline contract tests. No models, remote services or user data."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import phase_d as d
from verify_phase_d import verify


class Evaluation(unittest.TestCase):
    def test_locked_corpus_and_replay(self):
        cases=d.questions()
        self.assertEqual(len(cases),20)
        with contextlib.redirect_stdout(io.StringIO()):
            report=d.run(cases)
        self.assertEqual(verify(report),80)
        self.assertEqual(report["ledger_growth"],{"alpha":0,"beta":0})
        self.assertIsNone(report["stats"]["all"]["two-window"]["answer_exact"])
        self.assertNotEqual(report["decision"],"owner review")
        report["rows"][0]["chosen"]=["invented"]
        with self.assertRaises(ValueError):
            verify(report)

    def test_no_leak_or_withdrawal_and_unavailable_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=d.fixture(Path(tmp),"alpha")
            for arm in d.ARMS:
                for q,p,mode in (("What do you remember?","beta","recall"),
                                 ("What is my lab port?","alpha","off"),
                                 ("Travel airline","alpha","auto"),
                                 ("Project updates reminder","alpha","auto")):
                    self.assertEqual(d.choose(f,dict(p=p,q=q,mode=mode),arm)["chosen"],[])
            f["view"]["records"].pop()
            with self.assertRaises(ValueError):
                d.choose(f,dict(p="alpha",q="What do you remember?",mode="recall"),"two-window")

    def test_over_budget_sensitivity_not_accuracy(self):
        # Post-hoc mechanics check: equally topical choices. No designated winner.
        with tempfile.TemporaryDirectory() as tmp,patch.dict(d.AGES,I=[1,2,3],B=[0,8,16,24]):
            f=d.fixture(Path(tmp),"alpha")
            case=dict(p="alpha",mode="auto",
                q="Compare the schedules for project updates, incident reports and budget review.")
            selected={a:{f["by_ref"][ref] for ref in d.choose(f,case,a)["chosen"]} for a in d.ARMS}
            self.assertEqual(selected["two-window"],{"P","I"})
            self.assertEqual(selected["multiscale"],{"P","B"})

    def test_grounding_requires_exact_supplied_pair(self):
        record={"id":"L","value":"9090"}
        for answer in ([],[record,record],[dict(record,id="R")],[dict(record,value="8080")]):
            self.assertFalse(d.judge([record],{"L":"9090"},answer)["answer_exact"])
        self.assertFalse(d.judge([],{"L":"9090"},[record])["answer_exact"])
        self.assertTrue(d.judge([record],{"L":"9090"},[record])["answer_exact"])
        self.assertTrue(d.judge([],{},[])["answer_exact"])
        self.assertIsNone(d.rate(0,0))
        self.assertEqual(d.nearest95(list(range(1,21))),19)


if __name__=="__main__":
    unittest.main()
