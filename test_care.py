#!/usr/bin/env python3
"""Tests for care cues (care.py): matching, the per-profile list, the one-way
rule (Aida adds, only the user removes), commands, and cache refresh.
No model or DB needed. Run: ./.venv/bin/python test_care.py
"""
import sys
import tempfile
import time
from pathlib import Path

import yaml

import care
import routing


def _tmp() -> Path:
    return Path(tempfile.mkdtemp()) / "care_cues.yaml"


def test_short_high_stakes_messages_hit():
    p = _tmp()
    assert care.hits("is this mole cancer?", p) == [("mole", "health"), ("cancer", "health")]
    assert ("lease", "legal") in care.hits("should I sign the lease", p)
    assert care.hits("I smell a gas leak", p) == [("gas leak", "safety")]
    print("ok: short high-stakes messages are recognized")


def test_everyday_chat_does_not_hit():
    p = _tmp()
    for text in ("hello there", "thanks, that helps", "my parent rents a car",
                 "what a nice day", "molecule names", "taxi to the airport"):
        assert care.hits(text, p) == [], (text, care.hits(text, p))
    print("ok: everyday chat and look-alike words do not trigger care")


def test_plurals_case_and_phrases():
    p = _tmp()
    assert care.hits("MOLES and Taxes", p) == [("mole", "health"), ("tax", "money")]
    assert care.hits("chest   pain since noon", p) == [("chest pain", "health")]
    print("ok: plurals, any case and spaced phrases match")


def test_care_hits_lift_the_score_out_of_the_easy_band():
    p = _tmp()
    text = "is this mole cancer?"
    plain, _ = routing.difficulty(text)
    lifted, reasons = routing.difficulty(text, care.hits(text, p))
    assert plain < 0.2 <= lifted, (plain, lifted)
    assert any(r.startswith("care · health") for r in reasons), reasons
    print("ok: a care cue lifts a short message into the checked band, with a reason")


def test_user_and_aida_can_add_and_it_applies_at_once():
    p = _tmp()
    assert care.hits("my landlord sent a notice", p) == []
    ok, msg = care.add("landlord", "legal", added_by="aida", reason="missed a notice period", personal=p)
    assert ok, msg
    assert care.hits("my landlord sent a notice", p) == [("landlord", "legal")]
    entry = yaml.safe_load(p.read_text())["added"][0]
    assert entry["added_by"] == "aida" and entry["reason"] == "missed a notice period" and entry["at"]
    ok, _ = care.add("insulin", "health", personal=p)
    assert ok and care.cues(p)["insulin"]["added_by"] == "user"
    print("ok: added cues apply at once and record who, when and why")


def test_only_the_user_can_remove():
    p = _tmp()
    care.add("landlord", "legal", added_by="aida", personal=p)
    ok, msg = care.remove("landlord", by="aida", personal=p)
    assert not ok and "Only you" in msg
    ok, msg = care.remove("cancer", by="aida", personal=p)
    assert not ok and "cancer" in care.cues(p)
    ok, _ = care.remove("landlord", by="user", personal=p)
    assert ok and "landlord" not in care.cues(p)
    print("ok: Aida cannot remove any cue; the user can")


def test_user_disables_a_shipped_cue_and_aida_cannot_revive_it():
    p = _tmp()
    ok, _ = care.remove("fever", by="user", personal=p)
    assert ok and care.hits("a fever dream of a movie", p) == []
    ok, msg = care.add("fever", "health", added_by="aida", personal=p)
    assert not ok and "Only you" in msg, msg
    ok, _ = care.add("fever", "health", added_by="user", personal=p)
    assert ok and care.hits("fever", p) == [("fever", "health")]
    print("ok: a cue the user disabled stays off until the user turns it back on")


def test_bad_input_is_refused():
    p = _tmp()
    assert not care.add("x", personal=p)[0]
    assert not care.add("rm -rf /", personal=p)[0]
    assert not care.add("landlord", "gossip", personal=p)[0]
    assert not care.add("cancer", personal=p)[0], "duplicate of a shipped cue"
    assert not care.add("ok", added_by="model", personal=p)[0]
    print("ok: malformed terms, categories, duplicates and unknown adders are refused")


def test_commands():
    p = _tmp()
    out = care.command(":care", p)
    assert out.startswith("[care:") and "health:" in out
    assert "added" in care.command(":care add sublet legal", p)
    assert care.cues(p)["sublet"]["category"] == "legal"
    assert "(user)" in care.command(":care list", p)
    assert "removed" in care.command(":care remove sublet", p)
    assert "usage" in care.command(":care frobnicate", p)
    assert care.command("care about this", p) is None
    assert care.command(":careful", p) is None
    print("ok: :care lists, adds, removes and explains itself")


def test_cache_refreshes_when_the_file_changes():
    p = _tmp()
    assert care.hits("my landlord", p) == []
    time.sleep(0.01)
    p.write_text(yaml.safe_dump({"added": [{"term": "landlord", "category": "legal",
                                            "added_by": "user"}]}))
    assert care.hits("my landlord", p) == [("landlord", "legal")], "hand edits apply"
    print("ok: hand edits to the list apply without a restart")


def test_matching_stays_cheap():
    import timeit
    p = _tmp()
    text = "Why does a self-check miss its own errors? Compare two fixes and their trade-offs."
    per = timeit.timeit(lambda: care.hits(text, p), number=2000) / 2000
    assert per < 0.001, f"{per * 1e6:.0f} µs per message"
    print(f"ok: matching costs {per * 1e6:.0f} µs per message")


if __name__ == "__main__":
    tests = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for t in tests:
        try:
            t()
        except Exception as e:
            failed += 1
            print(f"[FAIL] {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
