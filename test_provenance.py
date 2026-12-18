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
from schemas import ContextState, PersonaFact, ThreadDelta, DeliberatedBelief, to_json


class Provenance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(storage, "_DB_PATH", self.root / "db"))
        self.enterContext(patch.object(storage, "_db", None))
        self.audit = self.enterContext(patch("corrigibility.record_correction_event"))
        storage.init_db()
        self.state = ContextState()
        self.state.persona.facts = [PersonaFact("I use Python"), PersonaFact("I use C++")]
        self.state.beliefs.beliefs = [DeliberatedBelief(text="private", id="abcd12345678")]
        self.state.beliefs.archived = [DeliberatedBelief(text="archived", archived=True)]
        self.state.thread_deltas = [ThreadDelta(insight_gained="private summary")]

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
