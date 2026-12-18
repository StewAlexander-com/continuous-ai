"""Frozen, synthetic selection tests. The original blind set is now regression data."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import admission
import selection

LOCKED = """P|What schedule did I set for project updates?
I|When are incident reports due?
T|Which template should I use for project updates?
P|What day do I send the project update?
PI|Compare the schedules for project updates and incident reports.
N|What is 18 times 7?
N|How do I schedule a dentist appointment?
N|What reminder did I set for project updates?
N|Who signs off on incident reports?
A|What is my reporting schedule?
A|Which day was it again, Monday or Friday?
H|What was my project updates schedule last year?
"""
NOW = datetime(2026,12,18,18,tzinfo=timezone.utc)
PROFILE="a"*32


class Selection(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db=Path(temp.name)/"review.shadow"/"decisions.sqlite"
        self.clock=self.enterContext(patch.object(admission,"datetime"))
        self.clock.now.return_value=NOW-timedelta(days=60)
        self.s=admission.Shadow(self.db,PROFILE,example=True)
        self.p=self.pref("Project updates","Schedule","Every Monday")
        self.i=self.pref("Incident reports","Schedule","Every Friday")
        self.t=self.propose("Template","Include a Monday checklist")
        self.submit("review",target=self.t,challenge=dict(reason="Uses the agreed schedule.",
            alternative="The checklist may not be needed.",reopen="If the schedule changes."))
        self.pending=self.propose("Reminder","Prepare a draft on Sunday")
        self.view=self.s.view()

    def submit(self,op,**fields):
        data=self.s.apply(dict(op=op,profile=PROFILE,version=self.s.view()["version"],**fields))
        return data["events"][-1]["ref"]

    def pref(self,scope,prop,value):
        return self.submit("preference",scope=scope,property=prop,value=value)

    def propose(self,prop,value):
        return self.submit("hypothesis",scope="Project updates",property=prop,value=value,
                           supports=[[self.p]])

    def ask(self,q,**opts):
        return selection.select(self.view,q,profile=PROFILE,now=NOW,**opts)["receipt"]

    def test_disclosed_questions(self):
        self.assertEqual(hashlib.sha256(LOCKED.encode()).hexdigest(),
                         "a542c0a47e2d398b51fdba2cbd34527727a30a307bbcd65906354089222367ec")
        refs={"P":self.p,"I":self.i,"T":self.t}
        for line in LOCKED.splitlines():
            label,q=line.split("|")
            with self.subTest(question=q):
                receipt=self.ask(q)
                self.assertEqual(set(receipt["selected"]),{refs[c] for c in label if c in refs})
                if label in ("A","H","N"):
                    self.assertEqual(receipt["outcome"],dict(A="clarify scope",
                                     H="historical time required",N="no relevant memory")[label])
                self.assertEqual(selection.check(self.view,q,receipt,profile=PROFILE),"match")
                self.assertEqual(receipt["injected"]+receipt["cited"],[])
                self.assertNotIn(self.pending,receipt["selected"])

    def test_time_normalization_and_revocation(self):
        q="What was my project updates schedule last year?"
        self.assertEqual(self.ask(q,as_of="")["outcome"],"historical time required")
        self.clock.now.return_value=NOW-timedelta(days=2)
        self.submit("correct",target=self.p,value="Every Tuesday")
        self.view=self.s.view()
        past=NOW-timedelta(days=20)
        self.assertEqual(self.ask(q,as_of=past)["selected"],[self.p])
        nowref=self.p.split(":")[0]+":2"
        self.assertEqual(self.ask("Project update schedule")["selected"],[nowref])
        self.assertEqual(self.ask("Project update template")["selected"],[])
        self.submit("withdraw",target=nowref)
        self.view=self.s.view()
        self.assertFalse(self.ask(q,as_of=past)["selected"])
        with self.assertRaises(ValueError):
            self.ask(q,as_of=NOW+timedelta(hours=1))
        with self.assertRaises(ValueError):
            self.ask(q,as_of="2026-10-01")

    def test_scope_receipt_and_stale_check(self):
        q="What is my schedule?"
        receipt=self.ask(q,scope="Incident reports")
        self.assertEqual(receipt["selected"],[self.i])
        self.assertEqual(selection.check(self.view,q,receipt,profile=PROFILE,scope="Incident reports"),"match")
        self.assertEqual(selection.check(self.view,q,receipt,profile=PROFILE,scope="Project updates"),"mismatch")
        for text in (q,"Every Monday","Incident reports","Prepare a draft"):
            self.assertNotIn(text,json.dumps(receipt))
        self.assertEqual(selection.check(self.view,q,dict(receipt,budget=9),profile=PROFILE),"mismatch")
        missing=deepcopy(self.view)
        missing["records"].pop()
        self.assertEqual(selection.check(missing,q,receipt,profile=PROFILE),"indeterminate")
        self.submit("withdraw",target=self.i)
        self.assertEqual(selection.check(self.s.view(),q,receipt,profile=PROFILE),"stale")

    def test_off_fresh_foreign(self):
        for mode in ("off","fresh"):
            out=selection.select(None,"Remember everything",mode=mode,profile=PROFILE)
            self.assertEqual(out["receipt"]["coverage"],"not searched")
            self.assertEqual(out["receipt"]["decisions"],[])
        denied=selection.select(self.view,"Remember everything",profile="elsewhere")
        self.assertFalse(denied["matches"])
        self.assertNotIn(PROFILE,json.dumps(denied))

    def test_restriction_overrides_recall(self):
        for q in ("Do not use memory. What is my project updates schedule?",
                  "Do not recall my project updates template.",
                  "Please forget the project updates schedule.",
                  "Don’t use my saved incident reports schedule.",
                  "Answer from scratch: what is my project updates schedule?"):
            receipt=selection.select(None,q,profile=PROFILE,mode="recall")["receipt"]
            self.assertEqual(receipt["outcome"],"memory disabled")
            self.assertFalse(receipt["decisions"])

    def test_partial_scope_is_not_a_topic(self):
        for q in ("When should I update my laptop?", "When should I report a stolen bike?",
                  "When are the weather reports due?", "Do you remember my dentist appointment template?",
                  "How do I update the project schedule in Excel?"):
            self.assertEqual(self.ask(q)["outcome"],"no relevant memory")
        self.assertEqual(self.ask("What was the project updates schedule two months ago?")["outcome"],
                         "historical time required")
        self.assertEqual(self.ask("When are incident reports due?",scope="Project updates")["outcome"],
                         "clarify scope")
        self.assertEqual(self.ask("Should I send the project updates on Monday?")["selected"],[self.p])
        for q in ("What was my incident reports schedule last Tuesday?",
                  "What was my project updates schedule in March?"):
            self.assertEqual(self.ask(q)["outcome"],"historical time required")

    def test_full_scan_rare_and_direct_link(self):
        for n in range(10):
            self.pref("Archive "+str(n),"Color","Blue")
        rare=self.pref("Lighthouse","Beacon","Amber")
        self.view=self.s.view()
        self.assertEqual(self.ask("Lighthouse beacon",budget=1)["selected"],[rare])
        self.assertEqual(self.ask(rare)["selected"],[rare])
        self.assertFalse(self.ask(self.pending)["selected"])
        self.assertEqual(len(self.ask("Lighthouse beacon")["decisions"]),len(self.view["records"]))
        result=self.ask("What do you remember?",budget=2)
        self.assertEqual(len(result["selected"]),2)
        self.assertIn("outside budget",[d["reason"] for d in result["decisions"]])

    def test_owner_recall_is_not_a_model_hypothesis(self):
        self.assertEqual(self.ask("What are my preferences for project updates?")["selected"],[self.p])
        self.assertEqual(set(self.ask("List my preferences")["selected"]),{self.i,self.p})
        self.assertFalse(self.ask("What are my preferences for dentistry?")["selected"])

    def events(self,days):
        return [dict(at=(NOW-timedelta(days=d)).isoformat(),family="task-"+str(i),kind="task")
                for i,d in enumerate(days)]

    def test_multiscale_examples_missing_coverage_and_echoes(self):
        for days,d4,d8,blocks in [([0,1,2,3],1.414,1,1),([0,7,14,21],0,.25,3),
                                 ([0,5,6,7],-.707,1,1),([0,0,0,0],.354,.25,1)]:
            events=self.events(days)
            timing=selection.temporal(events,range(32),NOW)
            self.assertAlmostEqual(timing["contrasts"]["4"],d4,places=3)
            self.assertAlmostEqual(timing["contrasts"]["8"],d8,places=3)
            self.assertEqual(timing["blocks"],blocks)
        event=self.events([0])[0]
        echoes=[dict(event,kind="model",family=str(i)) for i in range(100)]
        echoes+= [dict(event,at=(NOW-timedelta(days=i)).isoformat()) for i in range(5)]
        self.assertEqual(selection.temporal(echoes,range(32),NOW)["recent"],1)
        self.assertIsNone(selection.temporal([event],range(7),NOW)["contrasts"]["4"])
        self.assertEqual(selection.temporal(self.events([-2]),range(32),NOW)["recent"],0)
        shifted=NOW.astimezone(timezone(timedelta(hours=10)))
        self.assertEqual(selection.temporal([event],range(32),shifted)["recent"],1)

    def test_frequency_can_only_break_topic_ties(self):
        activity={ref:dict(ref=ref,profile=PROFILE,as_of=NOW.isoformat(),covered=list(range(32)),
                           events=self.events(range(8) if ref==self.i else [30]))
                  for ref in self.view["eligible"]}
        q="Compare schedules for project updates and incident reports"
        self.assertEqual(self.ask(q,activity=activity,budget=1)["selected"],[self.i])
        self.assertEqual(self.ask("Project update schedule",activity=activity)["selected"],[self.p])
        activity[self.i]["covered"]=[]
        self.assertEqual(self.ask(q,activity=activity)["selected"],sorted([self.i,self.p]))

    def test_read_only_database_and_failed_writes(self):
        before=self.db.read_bytes()
        ro=admission.Shadow(self.db,PROFILE,readonly=True)
        self.assertEqual(ro.view(),self.view)
        with self.assertRaises(ValueError):
            ro.apply(dict(profile=PROFILE,version=self.view["version"],op="withdraw",target=self.p))
        self.assertEqual(self.db.read_bytes(),before)

    def test_exported_receipt_replays_without_data_changes(self):
        from verify_selection import verify
        query="When are incident reports due?"
        receipt=json.loads(json.dumps(self.ask(query)))
        missing=self.db.parent/"absent.sqlite"
        self.assertEqual(verify(missing,receipt,query),"indeterminate")
        self.assertEqual(verify(missing,self.ask(query,mode="off"),query),"match")
        self.assertFalse(missing.exists())
        before=self.db.read_bytes()
        self.assertEqual(verify(self.db,receipt,query),"match")
        self.assertEqual(verify(self.db,receipt,"Other query"),"mismatch")
        self.assertEqual(self.db.read_bytes(),before)
        self.submit("withdraw",target=self.i)
        self.assertEqual(verify(self.db,receipt,query),"stale")

    def test_browser_revalidation_and_disabled_path(self):
        import memory_service
        import storage
        from schemas import ContextState
        path=self.db.parent.parent/"review"
        body=dict(action="selection",question="Project update schedule",profile=PROFILE,
                  version=self.view["version"])
        with patch.dict(os.environ,AIDA_SELECTION_PREVIEW="1",AIDA_SHADOW_REVIEW="1",
                        SEEDLING_DB_PATH=str(path)),patch.object(storage,"_DB_PATH",path), \
             patch.object(memory_service,"load",return_value=ContextState(profile_id=PROFILE)) as load:
            selection.browser_select(dict(body,mode="fresh"))
            load.assert_not_called()
            before=self.db.read_bytes()
            class Frozen(datetime):
                @classmethod
                def now(cls,tz=None):
                    return cls.fromtimestamp(NOW.timestamp(),tz)
            with patch.object(selection,"datetime",Frozen):
                result=selection.browser_select(body)
            self.assertEqual(self.db.read_bytes(),before)
            self.assertEqual(result["receipt"]["selected"],[self.p])
            with self.assertRaises(ValueError):
                selection.browser_select(dict(body,activity={}))
            changed=deepcopy(self.view)
            changed["version"]+=1
            with patch.object(admission.Shadow,"view",side_effect=[self.view,changed]), \
                 patch.object(selection,"datetime",Frozen),self.assertRaisesRegex(ValueError,"withheld"):
                selection.browser_select(body)


if __name__=="__main__":
    unittest.main()
