"""Owner preference decision tests on synthetic data only."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import httpx

import evidence_game as game
import phase_d as d
import remediate


class Remediation(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.profiles={p:d.fixture(self.root,p) for p in ("alpha","beta")}
        self.f=self.profiles["alpha"]

    def test_actions_follow_worst_case(self):
        for worlds,want in [([()],"abstain"),([("a",)],("a",)),
                            ([("a",),("b",)],"clarify"),([("a","b")],("a","b")),
                            ([("a","b","c")],"clarify")]:
            move,matrix=game.solve(worlds)
            self.assertEqual(move,want)
            self.assertEqual(max(r["floor"] for r in matrix),
                             next(r["floor"] for r in matrix if r["move"]==move))

    def test_all_three_disclosed_sets(self):
        for cases in (d.questions(),remediate.cases(),remediate.cases(True)):
            for n,c in enumerate(cases,1):
                f=self.profiles[c["p"]]
                result=remediate.select(f,c,"basic")
                with self.subTest(n=n,count=len(cases),q=c["q"]):
                    self.assertEqual({f["by_ref"][r] for r in result["selected"]},set(c["want"]))
                    if "action" in c:
                        self.assertEqual(result["action"],c["action"])

    def test_no_owner_or_privacy_consent_no_read(self):
        for q in ("Leave my saved data alone. What port does production use?",
                  "Please answer using only this message: what is the lab port?",
                  "Keep my saved preferences out of this. How would you format flight notes?",
                  "My colleague uses the same app. What is her lab port?",
                  "What was my lab port in March?", "What was the project updates schedule during the summer?"):
            with self.subTest(q=q):
                r=game.decide(None,q,profile="alpha",now=d.NOW)
                self.assertIsNone(r["snapshot"])
                self.assertEqual(r["action"],"abstain")

    def test_mixed_requests_do_not_silently_drop_unsupported_slots(self):
        for q in ("What is the lab port and its IP address?",
                  "What is the format for flight notes and the reminder for project updates?",
                  "When do the travel and budget review reminders go out?",
                  "What is the USB port on a lab computer?"):
            self.assertFalse(game.decide(self.f["view"],q,profile="alpha",now=d.NOW)["selected"])

    def test_revocation_and_tampered_answer(self):
        ledger=d.admission.Shadow(self.f["path"],"alpha")
        q="What is the port in the lab?"
        r=game.decide(self.f["view"],q,profile="alpha",now=d.NOW)
        self.assertEqual(game.present(ledger,q,r,profile="alpha",now=d.NOW)[0]["value"],"9090")
        with self.assertRaises(ValueError):
            game.present(ledger,q,dict(r,selected=[self.f["ids"]["R"]]),profile="alpha",now=d.NOW)
        ledger.apply(dict(op="withdraw",target=self.f["ids"]["L"],profile="alpha",
                          version=self.f["view"]["version"]))
        with self.assertRaises(ValueError):
            game.present(ledger,q,r,profile="alpha",now=d.NOW)
        self.assertEqual(game.decide(self.f["view"],q,profile="beta",now=d.NOW)["selected"],[])

    def test_real_loopback_ui_and_receipt(self):
        import local_ui
        import memory_service
        import storage
        from schemas import ContextState
        path=self.root/".aida-test-db-remediation"
        dest=self.root/(path.name+".shadow")/"decisions.sqlite"
        dest.parent.mkdir()
        self.f["path"].rename(dest)
        self.enterContext(patch.dict(os.environ,AIDA_GAME_PREVIEW="1",AIDA_SHADOW_REVIEW="1"))
        self.enterContext(patch.object(storage,"_DB_PATH",path))
        loader=self.enterContext(patch.object(memory_service,"load",return_value=ContextState(profile_id="alpha")))
        server,url=local_ui.make_server(local_ui.App({}))
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.05},daemon=True).start()
        self.addCleanup(server.shutdown)
        origin,key=url.split("/#")
        client=self.enterContext(httpx.Client(base_url=origin,trust_env=False,headers={"Origin":origin,"X-Aida":key}))
        def call(q,**kw):
            return client.post("/api",json=dict(action="grounded",profile="alpha",mode="auto",
                question=q,version=self.f["view"]["version"],**kw)).json()["data"]
        before=dest.read_bytes()
        r=call("Keep my saved data out of this. What is my lab port?")
        self.assertFalse(r["matches"])
        loader.assert_not_called()
        self.assertEqual(call("Which port should I use?")["receipt"]["action"],"clarify")
        self.assertEqual(call("Find the USB port in the lab")["receipt"]["action"],"abstain")
        q="List the ports for both lab and production."
        result=call(q)
        self.assertEqual({x["value"] for x in result["matches"]},{"443","9090"})
        self.assertEqual(call(q,receipt=result["receipt"]),"match")
        self.assertNotIn(q,json.dumps(result["receipt"]))
        self.assertEqual(dest.read_bytes(),before)


if __name__=="__main__":
    unittest.main()
