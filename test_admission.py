"""Phase B acceptance: synthetic only. No model calls or personal profiles."""
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import admission as gate
import local_ui
import memory_service as memory
import memory_transfer as transfer
from mcm import _format_context_injection
import provenance
from schemas import ContextState, DeliberatedBelief, PersonaFact, ThreadDelta, to_json
import storage


CHALLENGE = dict(reason="The template follows the explicit preference.",
                 alternative="An individual task may override this choice.",
                 reopen="Recheck if the preference changes.")


class Admission(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.profile = "a"*32
        self.path = self.root/"ledger.sqlite"
        self.s = gate.Shadow(self.path,self.profile)

    def cmd(self, op, **kw):
        return dict(profile=self.profile,version=self.s.view()["version"],op=op,**kw)

    def run_op(self, op, **kw):
        return self.s.apply(self.cmd(op,**kw))

    def pref(self,value="8080",scope="lab",prop="port"):
        return self.run_op("preference",scope=scope,property=prop,value=value)["events"][-1]["ref"]

    def propose(self, name, groups):
        return self.run_op("hypothesis",scope="lab",property=name,value=name+" proposal",
                           supports=groups)["events"][-1]["ref"]

    def derive(self, name, groups):
        ref = self.propose(name,groups)
        self.assertIn(ref,self.run_op("review",target=ref,challenge=CHALLENGE)["eligible"])
        return ref

    def row(self,ref):
        return next(x for x in self.s.view()["records"] if x["ref"] == ref)

    def test_sources_stay_pending_and_are_not_duplicated(self):
        state = ContextState(profile_id=self.profile)
        marker = "I prefer short reports"
        state.persona.facts = [PersonaFact(marker,source_thread_id=s)
                               for s in ("user:direct","user:correction","thread-id","")]
        state.persona.facts[2].provenance["imported"] = True
        f = state.persona.facts[3]
        f.provenance=provenance.start("unknown","",f.promoted_at,legacy=True)
        state.beliefs.beliefs = [DeliberatedBelief(text=marker,source=s)
            for s in ("inferred","deliberation","document:abcd","collaborative","reflection")]
        state.thread_deltas=[ThreadDelta(insight_gained=marker)]
        first = self.s.observe(state,expected=0)
        self.assertEqual(first["eligible"],[])
        self.assertEqual(len(first["records"]),12)
        self.assertEqual({r["status"] for r in first["records"]},{"pending"})
        self.assertNotIn(marker,json.dumps(first))
        self.assertEqual(self.s.observe(state,expected=first["version"]),first)
        previous=first["records"][0]["ref"]
        state.persona.facts.pop(0)
        self.s.observe(state,expected=first["version"])
        self.assertEqual(self.row(previous)["status"],"restricted")
        with self.assertRaises(ValueError):
            self.run_op("review",target=previous,challenge=CHALLENGE)

    def test_delayed_snapshot_cannot_restrict_newer_revision(self):
        from copy import deepcopy
        old=ContextState(profile_id=self.profile)
        fact=PersonaFact("Old",source_thread_id="user:direct")
        old.persona.facts=[fact]
        before=self.s.observe(old,expected=0)
        new=deepcopy(old)
        new.persona.facts=[fact.corrected("New","preference","user:correction")]
        current=self.s.observe(new,expected=before["version"])
        for token in (before["version"],current["version"]):
            with self.assertRaises(ValueError):
                self.s.observe(old,expected=token)
        self.assertEqual(current,self.s.observe(new,expected=current["version"]))
        self.assertEqual([r["revision"] for r in current["records"]
                          if r["status"]=="pending" and r["id"].startswith("fact:")],[2])

    def test_conflict_no_vote_and_narrower_scope(self):
        a=self.pref()
        for _ in range(3):
            self.pref()
        prod=self.pref(scope="production")
        self.assertEqual(set(self.s.view()["eligible"]),{a,prod})
        self.pref("9090",scope="LAB")
        self.assertEqual(self.s.view()["eligible"],[prod])
        self.assertEqual(self.row(a)["status"],"disputed")
        self.assertEqual(self.row(prod)["status"],"eligible")
        result=self.run_op("resolve",target=a)
        self.assertEqual(set(result["eligible"]),{prod,a[:-1]+"2"})
        self.assertEqual(self.row(a[:-1]+"2")["value"],"8080")

    def test_seed_is_not_owner_testimony(self):
        example=gate.Shadow(self.path,self.profile,example=True)
        seeded=example.apply(self.cmd("preference",scope="lab",property="port",value="8080"))
        self.assertTrue(all(e["actor"]=="example setup" for e in seeded["events"]))
        ref=seeded["eligible"][0]
        self.assertIn("simulated",self.row(ref)["review"]["reviewer"])
        updated=self.run_op("correct",target=ref,value="9090")
        self.assertEqual(updated["events"][-1]["actor"],"local review")
        self.assertNotIn("simulated",self.row(updated["eligible"][0])["review"]["reviewer"])

    def test_hypothesis_cannot_overrule_owner(self):
        a=self.pref("short",prop="length")
        ref=self.propose("length",[[a]])
        result=self.run_op("review",target=ref,challenge=CHALLENGE)
        self.assertEqual(result["eligible"],[a])
        self.assertEqual(self.row(ref)["status"],"pending")

    def test_historical_event_drift_and_reordering(self):
        from verify_shadow import verify
        self.pref()
        events=self.s.view()["events"]
        gate.verify_events(events,self.profile)
        package=dict(profile=self.profile,policy=gate.POLICY,version=len(events),events=events)
        self.assertEqual(verify(package)["eligible"],self.s.view()["eligible"])
        with self.assertRaises(ValueError):
            verify(dict(package,events=events[:-1]))
        for key, bad in (("at","not a time"),("claim_hash","wrong"),("source","other"),
                         ("supports",[["foreign"]]),("reason","different")):
            with self.assertRaises(ValueError):
                gate.verify_events([dict(events[0],**{key:bad}),events[1]],self.profile)
        with self.assertRaises(ValueError):
            gate.verify_events(events[::-1],self.profile)

    def test_failed_or_incomplete_review_has_no_authority(self):
        a=self.pref()
        ref=self.propose("template",[[a]])
        for bad in (None,{},dict(CHALLENGE,alternative=""),dict(CHALLENGE,reason="OK"),
                    dict(CHALLENGE,alternative="No objection found.")):
            self.assertNotIn(ref,self.run_op("review",target=ref,challenge=bad)["eligible"])
        for result in (None,{"reason":"ok"}):
            with patch.object(gate,"review",return_value=result):
                self.assertNotIn(ref,self.run_op("review",target=ref,challenge=CHALLENGE)["eligible"])
        with patch.object(gate,"review",side_effect=TimeoutError):
            self.run_op("correct",target=a,value="9090")
            self.assertEqual(self.s.view()["eligible"],[])
            self.assertEqual(self.row(ref)["status"],"suspended")
            self.run_op("withdraw",target=a[:-1]+"2")
        self.assertEqual(self.row(a[:-1]+"2")["status"],"withdrawn")

    def test_revision_cascade_alternative_and_delayed_worker(self):
        a=self.pref()
        d=self.pref("fallback",prop="secondary")
        b=self.derive("template",[[a]])
        c=self.derive("report",[[b]])
        independent=self.derive("independent",[[b],[d]])
        both=self.derive("both",[[a,d]])
        waiting=self.propose("worker",[[a]])
        delayed=self.cmd("review",target=waiting,challenge=CHALLENGE)
        result=self.run_op("correct",target=a,value="9090")
        successor=a.split(":")[0]+":2"
        self.assertEqual(set(result["eligible"]),{d,independent,successor})
        self.assertEqual(self.row(successor)["replaces"],a)
        self.assertEqual(self.row(a)["status"],"superseded")
        for ref in (b,c,both,waiting):
            self.assertEqual(self.row(ref)["status"],"suspended")
        with self.assertRaises(ValueError):
            self.s.apply(delayed)
        with self.assertRaises(ValueError):
            self.run_op("review",target=waiting,challenge=CHALLENGE)
        self.assertEqual(gate.Shadow(self.path,self.profile).view(),result)

    def test_no_circular_support(self):
        rows={k:dict(status="eligible",kind="hypothesis",supports=[[parent]])
              for k,parent in (("b","c"),("c","b"))}
        self.assertFalse(gate.grounded(rows))
        rows["a"]=dict(status="eligible",kind="preference")
        rows["b"]["supports"].append(["a"])
        self.assertEqual(gate.grounded(rows),{"a","b","c"})

    def test_foreign_profile_stale_and_forged_requests(self):
        a=self.pref()
        original=self.s.view()
        with self.assertRaises(ValueError):
            gate.Shadow(self.path,"other")
        with self.assertRaises(ValueError):
            self.s.observe(ContextState(profile_id="b"*32),expected=original["version"])
        req=self.cmd("withdraw",target=a)
        for changes in (dict(profile="other"),dict(target="absent"),dict(version=0),
                        dict(status="eligible"),dict(source="owner"),dict(version=None)):
            with self.assertRaises(ValueError):
                self.s.apply(dict(req,**changes))
        with self.assertRaises(ValueError):
            self.run_op("hypothesis",scope="production",property="rule",value="x",supports=[[a]])
        self.assertEqual(original,self.s.view())

    def test_transaction_crash_replay_and_redaction(self):
        a=self.pref("PRIVATE_TEST_VALUE")
        self.derive("template",[[a]])
        original=self.s.view()
        self.assertNotIn("PRIVATE_TEST_VALUE",json.dumps(original["events"]))
        command=self.cmd("correct",target=a,value="9090")
        with patch.object(self.s,"_invalidate",side_effect=OSError),self.assertRaises(OSError):
            self.s.apply(command)
        self.assertEqual(gate.Shadow(self.path,self.profile).view(),original)
        committed=self.s.apply(command)
        with self.assertRaises(ValueError):
            self.s.apply(command)
        self.assertEqual(committed,self.s.view())

    def test_modified_projection_blocks_preview(self):
        a=self.pref()
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE claims SET body=replace(body,'8080','9090') WHERE ref=?",(a,))
        db.close()
        with self.assertRaises(ValueError):
            self.s.view()

    def test_browser_opt_in_and_live_isolation(self):
        path=self.root/"live"
        self.enterContext(patch.object(storage,"_DB_PATH",path))
        self.enterContext(patch.object(storage,"_db",None))
        self.enterContext(patch.object(storage,"_connected_path",None))
        self.enterContext(patch.dict(os.environ,SEEDLING_DB_PATH=str(path),AIDA_SHADOW_REVIEW="0"))
        storage.init_db()
        state=ContextState(profile_id=self.profile)
        state.persona.facts=[PersonaFact("Original",source_thread_id="user:direct")]
        storage.save_context_state(state)
        app=local_ui.App({})
        with self.assertRaises(ValueError):
            app.call({"action":"shadow"})
        def snapshot():
            s=memory.load()
            return (to_json(s),_format_context_injection(s),
                    transfer.select(s,["f0"],memory.describe(s)["revision"]),
                    storage._get_db().open_table("context_states").version)
        before=snapshot()
        os.environ["AIDA_SHADOW_REVIEW"]="1"
        view=app.call({"action":"shadow"})
        result=app.call(dict(action="shadow",command=dict(profile=self.profile,version=view["version"],
            op="preference",scope="demo",property="style",value="NEVER_IN_CHAT")))
        self.assertEqual(len(result["eligible"]),1)
        self.assertEqual(snapshot(),before)
        self.assertNotIn("NEVER_IN_CHAT",json.dumps(snapshot()))


if __name__=="__main__":
    unittest.main()
