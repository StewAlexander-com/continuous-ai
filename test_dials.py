#!/usr/bin/env python3
"""Tests for dials (dials.py): when a message is cued, the three levels, the
guidance text, the per-profile list, routing lift and the session inject.
No model or DB needed. Run: ./.venv/bin/python test_dials.py
"""
import sys
import tempfile
import time
import types
from pathlib import Path

import yaml

import dials
import routing
import session as S


def _tmp() -> Path:
    return Path(tempfile.mkdtemp()) / "dial_cues.yaml"


def _ids(text, p=None):
    return [h["id"] for h in dials.hits(text, p or _tmp())]


def test_collapsed_verdicts_hit():
    assert _ids("Was quitting the right call? It worked out.") == ["outcome-decision"]
    assert _ids("I need this shipped, whatever it takes") == ["goal-means"]
    assert _ids("Should I trust him? Everyone says he's wrong") == ["person-claim"]
    assert _ids("is it safe to leave it on overnight") == ["likelihood-severity"]
    assert _ids("It’s technically true, so who’s right?") == ["measure-thing", "person-claim"]
    print("ok: one-word verdicts on two judgments are recognized")


def test_everyday_chat_does_not_hit():
    for text in ("hello there", "thanks, that helps", "what time is it in Tokyo",
                 "write a haiku about rain", "turn the dial up", "open the map",
                 "the keyboard shortcut for copy", "worthwhile read", "unsafe-ish"):
        assert _ids(text) == [], (text, _ids(text))
    print("ok: everyday chat and look-alike words do not trigger a split")


def test_three_levels():
    assert dials.level([], careful=False) == "none"
    assert dials.level([], careful=True) == "ask"
    assert dials.level(dials.hits("was it the right call", _tmp()), careful=False) == "split"
    assert dials.guidance([], careful=False) == ""
    print("ok: easy -> nothing, careful -> the question, cue -> the split test")


def test_guidance_carries_the_question_the_test_and_the_handoff():
    ask = dials.guidance([], careful=True)
    assert dials.TERRITORY_QUESTION in ask and "TWO JUDGMENTS" not in ask
    split = dials.guidance(dials.hits("was it the right call", _tmp()))
    assert dials.TERRITORY_QUESTION in split
    assert "how it turned out / whether the choice was sound" in split
    assert "a seed to test and not the answer" in split
    assert "do not split" in split                      # the independence test can say no
    assert "ask the user for the one fact" in split     # hand off; a self-check is not enough
    assert "Still answer" in split
    assert len(split) < 1200 and len(ask) < 400, (len(split), len(ask))
    print("ok: guidance asks the territory question, tests the split, hands off, stays short")


def test_user_asking_directly_gets_no_seed_and_at_most_two_seeds():
    g = dials.guidance(dials.hits("break this into two dials for me", _tmp()))
    assert "TWO JUDGMENTS" in g and "A possible pair" not in g
    many = dials.hits("is it safe, is it worth it, and was it the right call?", _tmp())
    assert len(many) == 3
    assert dials.guidance(many).count(" / ") == dials.MAX_SEEDS
    print("ok: a direct ask carries no seed; seeds are capped")


def test_personal_list_adds_replaces_and_disables():
    p = _tmp()
    p.write_text(yaml.safe_dump({
        "pairs": [{"id": "speed-care", "a": "how fast", "b": "how careful",
                   "cues": ["quick and dirty"]},
                  {"id": "goal-means", "a": "the aim", "b": "the method",
                   "cues": ["by hook or by crook"]}],
        "disabled": ["quality-fit"]}))
    assert _ids("just do it quick and dirty", p) == ["speed-care"]
    assert dials.hits("by hook or by crook", p)[0]["a"] == "the aim"
    assert _ids("whatever it takes", p) == []           # replaced by id
    assert _ids("is it worth it", p) == []              # disabled
    time.sleep(0.01)
    p.write_text("pairs: [oops")                        # broken file: shipped still work
    assert _ids("was it the right call", p) == ["outcome-decision"]
    print("ok: a profile list adds, replaces by id, disables; a broken one is ignored")


def test_dial_hit_lifts_score_out_of_the_easy_band():
    text = "was it the right call?"
    plain, _ = routing.difficulty(text)
    lifted, reasons = routing.difficulty(text, None, dials.hits(text, _tmp()))
    assert plain < 0.2 <= lifted, (plain, lifted)
    assert "two judgments: outcome-decision" in reasons
    r = routing.choose(text, fast_model="f", deep_model="d", dials=dials.hits(text, _tmp()))
    assert r.tier == "fast"                             # lifted to checked, not forced deep
    print("ok: a dial cue keeps thinking on without forcing the deep model")


def _session(user_text, **kw):
    events = []
    s = types.SimpleNamespace(
        _messages=[{"role": "system", "content": "BASE"}, {"role": "user", "content": user_text}],
        _log_event=lambda kind, data: events.append((kind, data)), **kw)
    s._dial_hits = lambda t: S.ThreadSession._dial_hits(s, t)
    return s, events


def test_session_inject_copy_only_and_levels():
    system = [{"role": "system", "content": "BASE"}]
    s, events = _session("hello there")
    assert S.ThreadSession._dials_inject(s, system) is system and events == []
    s, events = _session("was it the right call?")
    out = S.ThreadSession._dials_inject(s, system)
    assert system[0]["content"] == "BASE" and s._messages[0]["content"] == "BASE"
    assert out[0]["content"].startswith("BASE\n\nONE WORD MAY BE CARRYING TWO JUDGMENTS")
    S.ThreadSession._dials_inject(s, system)
    assert [e[0] for e in events] == ["dials"] and events[0][1]["level"] == "split"
    s, _ = _session("is this mole cancer?")             # care, no dial cue
    out = S.ThreadSession._dials_inject(s, system)
    assert "BEFORE YOU ANSWER" in out[0]["content"] and "TWO JUDGMENTS" not in out[0]["content"]
    print("ok: inject works on a copy, logs once per turn, picks the right level")


def test_session_inject_off_commands_and_attachments():
    system = [{"role": "system", "content": "BASE"}]
    s, _ = _session("was it the right call?", dials_enabled=False)
    assert S.ThreadSession._dials_inject(s, system) is system
    s, _ = _session(":care list")
    assert S.ThreadSession._dials_inject(s, system) is system
    s, _ = _session("[USER-ATTACHED FILE: a.txt]\nwhatever it takes\n" + "x" * 10)
    assert "TWO JUDGMENTS" not in S.ThreadSession._dials_inject(s, system)[0]["content"]
    print("ok: off switch, commands and attached text never trigger a split")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"\n{len(tests)} passed")
    sys.exit(0)
