"""Phase A contracts, isolated from the owner's database and correction log."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import memory_service as memory
import memory_transfer as transfer
import provenance
import storage
from mcm import MCM
from schemas import BeliefMemory, ContextState, PersonaFact, ThreadDelta, DeliberatedBelief, to_json


class Provenance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(storage, "_DB_PATH", self.root / "db"))
        self.enterContext(patch.object(storage, "_db", None))
        self.enterContext(patch.object(storage, "_connected_path", None))
        self.audit = self.enterContext(patch("corrigibility.record_correction_event"))
        storage.init_db()
        self.state = ContextState()
        self.state.persona.facts = [PersonaFact("I use Python"), PersonaFact("I use C++")]
        self.state.beliefs.beliefs = [DeliberatedBelief(text="private", id="abcd12345678")]
        self.state.beliefs.archived = [DeliberatedBelief(text="archived", archived=True)]
        self.state.thread_deltas = [ThreadDelta(insight_gained="private summary")]

    def test_profile_switch_requires_matching_owner_before_append(self):
        storage.save_context_state(self.state)
        first = storage._DB_PATH
        storage._DB_PATH = self.root / "other"
        storage.init_db()
        second = ContextState()
        second.persona.facts.append(PersonaFact("Other profile only"))
        storage.save_context_state(second)
        self.assertNotEqual(self.state.profile_id,second.profile_id)
        table = storage._get_db().open_table("context_states")
        version = table.version
        with self.assertRaises(ValueError):
            storage.save_context_state(self.state)
        self.assertEqual(version,table.version)
        self.assertEqual(memory.load().persona.facts,second.persona.facts)
        storage._DB_PATH = first
        self.assertEqual(memory.load().persona.facts,self.state.persona.facts)

    def test_replay_must_not_revive_a_different_claim(self):
        for old,new in [
            ("Public sharing is permitted","Public sharing is not permitted"),
            ("Archive reports every 30 days","Archive reports every 90 days"),
            ("The office opens every Monday","The office opens every other Monday"),
            ("The compiler supports C++ projects","The compiler supports C# projects"),
            ("Jordan supervises Alex for project Neptune","Alex supervises Jordan for project Neptune"),
        ]:
            with self.subTest(old=old):
                prior = DeliberatedBelief(text=old,archived=True,archived_reason="low_signal")
                pool = BeliefMemory(archived=[prior])
                self.assertEqual(pool.add_or_reinforce(new,"",.2,True,"second"),"added")
                self.assertEqual(pool.archived,[prior])
                self.assertNotEqual(pool.beliefs[0].id, prior.id)
                self.assertIsNone(prior.provenance["last_support"])
                active = BeliefMemory(beliefs=[DeliberatedBelief(text=old)])
                self.assertIn(active.add_or_reinforce(new,"",.2,True,"second"),("conflict","added"))
                self.assertEqual(active.beliefs[0].text,old)

    def test_document_cannot_rewrite_an_unrelated_source(self):
        pool = BeliefMemory()
        base = "Coastal weather patterns predict spring storms"
        pool.add_or_reinforce(base,"",.9,False,"conversation")
        pool.add_or_reinforce(base+" poorly","",.3,True,"second",source="document:deadbeef")
        self.state.beliefs = pool
        storage.save_context_state(self.state)
        pool = memory.load().beliefs
        removed = pool.quarantine_source("document:deadbeef")
        self.assertEqual([b.text for b in removed],[base+" poorly"])
        self.assertEqual([b.text for b in pool.beliefs],[base])
        self.assertEqual(pool.add_or_reinforce(base+" poorly","",.3,True,"third",
                                             source="document:deadbeef"),"skipped")
        self.assertEqual(pool.beliefs[0].provenance["revision"],1)
        self.assertEqual(pool.add_or_reinforce("Completely different wording.","",.3,True,"fourth",
                                             source="document:deadbeef"),"skipped")
        self.assertEqual(pool.add_or_reinforce("A different document.","",.3,True,"fifth",
                                             source="document:cafefeed"),"added")

    def test_retract_already_archived_document_survives_reload(self):
        b = DeliberatedBelief(text="Report totals",source="document:1234",archived=True,
                              archived_reason="low_signal")
        self.state.beliefs = BeliefMemory(archived=[b])
        self.assertEqual(self.state.beliefs.quarantine_source(b.source),[b])
        storage.save_context_state(self.state)
        pool = memory.load().beliefs
        self.assertIn("low_signal",pool.archived[0].archived_reason)
        self.assertFalse(pool.revive_if_present(b.text,"t",source=b.source))
        self.assertEqual(pool.add_or_reinforce(b.text,"",.2,True,"t",source=b.source),"skipped")
        self.assertEqual(pool.add_or_reinforce(b.text,"",.2,True,"u"),"added")
        self.assertNotEqual(pool.beliefs[0].id,b.id)
        self.assertEqual(pool.archived[0].id,b.id)

    def test_original_winner_keeps_identity_and_audit_points_to_both(self):
        m = MCM.__new__(MCM)
        m._state = self.state
        pool = self.state.beliefs = BeliefMemory()
        old = "Public sharing is permitted"
        new = "Public sharing is not permitted"
        pool.add_or_reinforce(old,"",.4,True,"first")
        self.assertEqual(pool.add_or_reinforce(new,"",.3,True,"second"),"conflict")
        first, second = [b.id for b in pool.beliefs]
        m.resolve_belief_conflict(old,"",.2,True,"decision")
        restored = memory.load().beliefs
        self.assertEqual(restored.beliefs[0].id,first)
        self.assertEqual(restored.archived[0].id,second)
        self.assertEqual(self.audit.call_args.kwargs["target_id"],first)
        self.assertIn(second,self.audit.call_args.kwargs["note"])
        self.assertEqual(restored.add_or_reinforce(new,"",.3,True,"again"),"conflict")
        self.assertEqual(restored.archived[0].id,second)

    def test_source_labels_cannot_contradict_record_family(self):
        self.state.persona.facts[0] = PersonaFact("Example","preference","user:direct")
        self.state.beliefs.beliefs[0] = DeliberatedBelief(text="Example",source="document:abcd")
        data = transfer.select(self.state,["f0","b0"],memory.describe(self.state)["revision"])
        forged = deepcopy(data)
        for key in ("origin","current"):
            forged["facts"][0]["provenance"][key]["kind"]="deliberation"
        with self.assertRaises(ValueError):
            transfer.validate(forged)
        data["beliefs"][0]["source"]="inferred"
        with self.assertRaises(ValueError):
            transfer.validate(data)

    def test_legacy_read_only_and_snapshot(self):
        raw = json.loads(to_json(self.state))
        raw.pop("profile_id")
        for f in raw["persona"]["facts"]:
            for key in ("id","promoted_at","provenance"):
                f.pop(key)
        for pool in ("beliefs","archived"):
            b = raw["beliefs"][pool][0]
            for key in ("source","provenance","formed_at","last_seen_at"):
                b.pop(key)
        raw["beliefs"]["archived"][0].pop("id")
        d = raw["thread_deltas"][0]
        d.pop("timestamp")
        d.pop("provenance")
        table = storage._get_db().open_table("context_states")
        table.add([dict(session_id=raw["session_id"], timestamp=raw["timestamp"],
                        state_json=json.dumps(raw))])
        version = table.version
        state = memory.load()
        rows = list(memory.inventory(state))
        self.assertEqual(rows, list(memory.inventory(memory.load())))
        self.assertEqual(version, table.version)
        self.assertEqual(rows[2]["record_id"], "belief:abcd12345678")
        self.assertEqual(rows[2]["recorded_source"], "unknown")
        self.assertEqual(rows[3]["status"], "archived")
        self.assertNotIn("private", json.dumps(rows))
        self.assertTrue(all(r["legacy"] and r["origin"]["at"] is None for r in rows))
        self.assertIsNone(state.thread_deltas[0].timestamp)
        data = transfer.select(state, ["f0","b0"], memory.describe(state)["revision"])
        self.assertIsNone(data["facts"][0]["promoted_at"])
        self.assertNotIn("1970-", transfer.preview(data))
        state.persona.facts.reverse()
        storage.save_context_state(state)
        self.assertEqual(list(memory.inventory(memory.load())), rows[1::-1]+rows[2:])
        with patch.object(storage,"__file__",str(self.root/"storage.py")):
            storage.snapshot(state, 0, "test")
        snap = json.loads(next((self.root/"snapshots").glob("*.json")).read_text())
        self.assertEqual(snap["state"]["profile_id"], state.profile_id)
        self.assertEqual(snap["state"]["persona"]["facts"][1]["id"], rows[0]["record_id"][5:])

    def test_correction_and_stale_selection(self):
        storage.save_context_state(self.state)
        old = next(memory.inventory(self.state))
        rev = memory.describe(self.state)["revision"]
        result = memory.change("edit", old["record_id"], "I use C#", rev)
        new = result["facts"][0]["provenance"]
        self.assertEqual(new["record_id"], old["record_id"])
        self.assertEqual(new["origin"], old["origin"])
        self.assertEqual(new["revision"], 2)
        self.assertNotEqual(old["claim_sha256"], new["claim_sha256"])
        self.assertEqual(self.audit.call_args.kwargs["target_id"], old["record_id"][5:])
        with self.assertRaises(ValueError):
            memory.change("forget", old["record_id"], "", rev)
        self.assertEqual(len(memory.load().persona.facts), 2)
        fresh = ContextState()
        storage.save_context_state(fresh)
        self.assertEqual(fresh.profile_id, self.state.profile_id)

    def test_live_correction_rollback_and_merge(self):
        m = MCM.__new__(MCM)
        m._state = self.state
        facts = self.state.persona.facts
        with patch.object(storage,"save_context_state",side_effect=OSError), self.assertRaises(OSError):
            m.correct_persona_fact(0,"日本語","identity","t")
        self.assertIs(self.state.persona.facts, facts)
        for text in ("I use C#", "日本語"):
            self.assertEqual(m.correct_persona_fact(0,text,"identity","t")[2], facts[0].id)
            self.assertEqual(len(self.state.persona.facts),2)
        self.assertEqual(m.correct_persona_fact(0,"I use C++","identity","t")[2], facts[1].id)
        remaining = memory.load().persona.facts
        self.assertEqual(len(remaining),1)
        self.assertEqual(remaining[0].provenance["last_support"]["ref"],"t")

    def test_transfer_and_collisions(self):
        storage.save_context_state(self.state)
        rows = list(memory.inventory(self.state))
        data = transfer.select(self.state,[rows[0]["record_id"],rows[2]["record_id"]],
                               memory.describe(self.state)["revision"])
        imported = transfer.validate(data)
        self.assertTrue(all(r["imported"] for r in memory.inventory(imported)))
        self.assertEqual(imported.persona.facts[0].id,self.state.persona.facts[0].id)
        bad = deepcopy(data)
        bad["facts"][0]["source_thread_id"] = "other"
        with self.assertRaises(ValueError):
            transfer.validate(bad)
        bad = deepcopy(data)
        bad["beliefs"].append(dict(bad["beliefs"][0],id="ABCD12345678"))
        with self.assertRaises(ValueError):
            transfer.validate(bad)
        data["version"] = 1
        data["facts"][0].pop("id")
        for key in ("facts","beliefs"):
            data[key][0].pop("provenance")
        self.assertTrue(all(r["legacy"] for r in memory.inventory(transfer.validate(data))))
        self.state.beliefs.archived[0].id = "abcd123456789"
        self.assertIsNone(self.state.beliefs.get_by_id("abcd"))
        self.assertIs(self.state.beliefs.get_by_id("abcd12345678"),self.state.beliefs.beliefs[0])
        self.state.beliefs.archived[0].id = "ABCD12345678"
        with self.assertRaises(ValueError):
            provenance.check_state(self.state)


if __name__ == "__main__":
    unittest.main()
