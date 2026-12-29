#!/usr/bin/env python3
"""Aida asking for the user's view when she is stuck, as steps any screen can use.

The terminal can stop and wait for an answer inside one call; a browser cannot.
These tests run the real session code with stand-in models and check that:
  * the one-call form (terminal) still behaves as before;
  * the same thing in separate steps (browser) gives the same result;
  * the browser's server offers the question, takes the answer and never
    weighs for a page that cannot show it.
No model, network or user data is used.
"""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import deliberation
import session

passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print(f"  [PASS] {name}")
    else:
        failed += 1
        print(f"  [FAIL] {name}")


REPLY = ("It depends on how much you value flexibility over income. However, "
         "the trade-off is real and I am not certain which side should win here.")
ASK = "Should I take the contract or stay freelance?"


class FakeMCM:
    def __init__(self, outcome="added"):
        self.outcome, self.promoted = outcome, []

    def resembles_persona_fact(self, text):
        return False

    def promote_belief(self, **kw):
        self.promoted.append(kw)
        return self.outcome


class Gate:
    def __init__(self):
        self.waits = 0

    def wait_for_clearance(self, limit):
        self.waits += 1
        return 0.0


def make(contested=True, scores=(0.3, 0.5, 0.5), enabled=True, resynth="A revised view."):
    """A session skeleton running the real wall code. `scores` are the critic's
    grades for synthesis, thesis and antithesis (weak and balanced = a wall)."""
    s = session.ThreadSession.__new__(session.ThreadSession)
    s.collaborative_wall_enabled = enabled
    s.thread_id, s.model_name = "t", "m"
    s.mcm = FakeMCM()
    s._memory_notices, s._critic_evals = [], []
    s._deliberation_count = 0
    s._wall_pending = None
    s._wall_ask_count, s._wall_last_ask_turn, s._assistant_turn_count = 0, -(10 ** 9), 5
    s.wall_act_cutoff, s.wall_coherence_floor = 0.70, 0.30
    s.wall_coherence_ceiling, s.wall_balance_margin = 0.65, 0.30
    s.wall_gate_cutoff, s.wall_gate_cooldown_turns, s.wall_gate_max_per_session = 0.5, 3, 3
    s._caution_applied_d, s._turns_since_correction = 0.0, None
    s._caution_wall_fired = False
    s._bg_draining = False
    s._fg_gate = Gate()
    grades = iter(scores)
    s.critic = SimpleNamespace(evaluate=lambda prompt, text: SimpleNamespace(coherence=next(grades)))
    s.calls = []
    s._chat_once = lambda model, messages: s.calls.append("front") or ""
    s._chat_once_background = lambda model, messages: s.calls.append("back") or ""
    s.events = []
    s._write_collab_event = lambda ev, provenance=None: s.events.append((ev, provenance))
    s._envelope_for_delib = lambda d, source="deliberation": None
    s.resynth = resynth
    return s


def fake_deliberate(contested, sess):
    def run(insight, thread_id, chat_fn, model, **kw):
        chat_fn(model, [])                      # records which path was used
        if "(The user pushed back:" in insight:
            return deliberation.Deliberation(thread_id, "now", insight, "still unsure",
                                             sess.resynth, 0.4, True)
        return deliberation.Deliberation(thread_id, "now", insight, "Income matters more.",
                                         "Flexibility probably matters more.", 0.5, contested)
    return run


def with_delib(s, contested=True):
    deliberation.deliberate = fake_deliberate(contested, s)
    return s


real_deliberate = deliberation.deliberate


def test_one_call_form():
    print("one call (terminal): agree, with the follow-up")
    s = with_delib(make())
    asked = []
    ev = s.collaborative_wall(ASK, REPLY, lambda q: asked.append(q) or "yes")
    check("she asks her lean, then one follow-up", len(asked) == 2
          and asked[0].startswith("I'm leaning toward:") and "as-is" in asked[1])
    check("a yes is recorded as agreement", ev and ev["user_response"] == "agree" and ev["promoted"])
    check("the view goes through the usual belief check, marked collaborative",
          len(s.mcm.promoted) == 1 and s.mcm.promoted[0]["source"] == "collaborative")
    check("what she says afterwards is kept for the screen",
          s._wall_outcome.startswith("Thank you."))
    check("nothing is left open", s._wall_pending is None)

    print("one call: a different view that changes hers")
    s = with_delib(make(), contested=False)
    ev = s.collaborative_wall(ASK, REPLY, lambda q: "Income pays the mortgage.")
    check("recorded as a counter that changed the view",
          ev["user_response"] == "counter" and ev["synthesis_changed"])
    check("the user's words are kept as the dissent",
          s.mcm.promoted[0]["dissent"] == "Income pays the mortgage."
          and s.mcm.promoted[0]["text"] == "A revised view.")
    check("she says what she now thinks", "A revised view." in s._wall_outcome)

    print("one call: a different view she does not adopt")
    s = with_delib(make(resynth="Flexibility probably matters more."), contested=False)
    ev = s.collaborative_wall(ASK, REPLY, lambda q: "Income pays the mortgage.")
    prov = s.events[-1][1]
    check("the overruled objection is kept, not dropped",
          not ev["synthesis_changed"] and prov.overruled_dissent == "Income pays the mortgage.")
    check("she says she still leans the same way", "still lean the same way" in s._wall_outcome)

    print("one call: no answer")
    s = with_delib(make())
    ev = s.collaborative_wall(ASK, REPLY, lambda q: "")
    check("logged as ignored; nothing kept",
          ev["user_response"] == "ignore" and not s.mcm.promoted and s._wall_outcome == "")

    print("one call: an ask that fails is treated as no answer")
    s = with_delib(make())

    def broken(q):
        raise RuntimeError("no keyboard")
    ev = s.collaborative_wall(ASK, REPLY, broken)
    check("no crash, logged as ignored", ev["user_response"] == "ignore")


def test_quiet_turns():
    print("turns that should not ask")
    s = with_delib(make(enabled=False))
    check("off in settings: nothing", s.collaborative_wall(ASK, REPLY, lambda q: "yes") is None
          and not s.calls)
    s = with_delib(make())
    check("an easy turn never reaches a model",
          s.wall_candidate("What time is it in Lisbon?", "It is a little after nine in the "
                           "evening in Lisbon right now, which is five hours ahead of you.") is None
          and not s.calls)
    s = with_delib(make(scores=(0.95, 0.9, 0.2)))
    check("a confident view is not a wall",
          s.collaborative_wall(ASK, REPLY, lambda q: "yes") is None and not s.events)
    s = with_delib(make())
    s._wall_ask_count = 3
    check("the per-session limit holds", s.wall_candidate(ASK, REPLY) is None)
    s = with_delib(make())
    s._wall_last_ask_turn = 4
    check("the gap between questions holds", s.wall_candidate(ASK, REPLY) is None)


def test_steps_match_one_call():
    print("separate steps (browser) match the one-call form")
    one = with_delib(make())
    ev1 = one.collaborative_wall(ASK, REPLY, lambda q: "yes")
    two = with_delib(make())
    question = two.wall_question(two.wall_candidate(ASK, REPLY))
    check("a question is held open", question and two._wall_pending)
    check("no second question while one is open", two.wall_candidate(ASK, REPLY) is None)
    first = two.wall_reply("yes")
    check("a bare yes on a contested view gets one follow-up", "ask" in first)
    done = two.wall_reply("")
    ev2 = done["event"]
    same = {k: v for k, v in ev1.items() if k != "ts"} == {k: v for k, v in ev2.items() if k != "ts"}
    check("same record as the one-call form", same)
    check("same belief kept", one.mcm.promoted == two.mcm.promoted)
    check("an answer with no open question does nothing",
          two.wall_reply("yes") == {"event": None})

    print("skipping")
    s = with_delib(make())
    s.wall_question(s.wall_candidate(ASK, REPLY))
    ev = s.wall_dismiss()
    check("a skip is logged as ignored and closes the question",
          ev["user_response"] == "ignore" and s._wall_pending is None and not s.mcm.promoted)

    print("weighing in the background")
    s = with_delib(make())
    q = s.wall_question(s.wall_candidate(ASK, REPLY), background=True)
    check("uses the background path, never the foreground one", q and s.calls == ["back"])
    check("each grade waits for any message in progress", s._fg_gate.waits == 3)
    s = with_delib(make())
    cand = s.wall_candidate(ASK, REPLY)
    s._bg_draining = True
    check("abandoned once the session is ending",
          s.wall_question(cand, background=True) is None and s._wall_pending is None
          and s._wall_ask_count == 0)


def wait_for(fn, limit=5.0):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(0.01)
    return False


def test_browser_server():
    print("the browser's server")
    import local_ui
    import seedling
    seedling.route_final_voice = lambda answer, sess, prefs, flags: (None, "")

    def app_with(s):
        app = local_ui.App({})
        s.chat = lambda text, **kw: REPLY
        app.session = s
        return app

    s = with_delib(make())
    app = app_with(s)
    out = app.call({"action": "chat", "text": ASK, "voiceUI": True})
    check("a page that cannot show her question gets none",
          out["weighing"] is False and app.ask["state"] == "idle" and not s.calls)

    hold = threading.Event()
    s = with_delib(make())
    inner = s._chat_once_background
    s._chat_once_background = lambda m, msgs: (hold.wait(5), inner(m, msgs))[1]
    app = app_with(s)
    out = app.call({"action": "chat", "text": ASK, "voiceUI": True, "ask": True})
    check("the reply returns at once while she weighs",
          out["text"] == REPLY and out["weighing"] is True and app.ask_view()["state"] == "weighing")
    hold.set()
    check("her question then becomes available", wait_for(lambda: app.ask["state"] == "asking"))
    view = app.ask_view()
    check("without the terminal's indentation",
          view["question"].startswith("I'm leaning toward:") and "\n  " not in view["question"])
    try:
        app.call({"action": "ask-answer", "id": view["id"] + 9, "text": "yes"})
        stale = False
    except ValueError:
        stale = True
    check("an answer to a question that is not open is refused", stale)
    step = app.call({"action": "ask-answer", "id": view["id"], "text": "yes"})
    check("a bare yes gets the follow-up", step["state"] == "asking" and step["followup"]
          and step["question"].startswith("You agree"))
    end = app.call({"action": "ask-answer", "id": step["id"], "text": "", "as_is": True})
    check("then she says what she did with it",
          end["state"] == "idle" and end["say"].startswith("Thank you.")
          and s.events[-1][0]["user_response"] == "agree")

    s = with_delib(make())
    app = app_with(s)
    app.call({"action": "chat", "text": ASK, "voiceUI": True, "ask": True})
    wait_for(lambda: app.ask["state"] == "asking")
    app.call({"action": "chat", "text": "What time is it in Lisbon?", "voiceUI": True, "ask": True})
    check("a new message instead of an answer skips the question",
          app.ask["state"] == "idle" and s.events[-1][0]["user_response"] == "ignore")

    s = with_delib(make())
    app = app_with(s)
    app.call({"action": "chat", "text": ASK, "voiceUI": True, "ask": True})
    wait_for(lambda: app.ask["state"] == "asking")
    view = app.ask_view()
    out = app.call({"action": "ask-answer", "id": view["id"], "skip": True})
    check("Skip closes it and keeps nothing",
          out["state"] == "idle" and out["say"] == "" and not s.mcm.promoted)

    s = with_delib(make())
    s.end = lambda: None
    app = app_with(s)
    app.call({"action": "chat", "text": ASK, "voiceUI": True, "ask": True})
    wait_for(lambda: app.ask["state"] == "asking")
    app.finish()
    check("ending the session closes any open question", app.ask["state"] == "idle")


def test_log_file():
    print("the question log on disk")
    with tempfile.TemporaryDirectory() as tmp:
        old = session._COLLAB_DIR
        session._COLLAB_DIR = Path(tmp) / "collaborate_ledger"
        try:
            s = with_delib(make(), contested=False)
            del s._write_collab_event            # use the real writer
            s.collaborative_wall(ASK, REPLY, lambda q: "Income pays the mortgage.")
            rows = [json.loads(line) for line in
                    (session._COLLAB_DIR / "wall_events.jsonl").read_text().splitlines()]
        finally:
            session._COLLAB_DIR = old
    check("one row, with what the user said",
          len(rows) == 1 and rows[0]["provenance"]["user_input"] == "Income pays the mortgage.")


if __name__ == "__main__":
    try:
        test_one_call_form()
        test_quiet_turns()
        test_steps_match_one_call()
        test_browser_server()
        test_log_file()
    finally:
        deliberation.deliberate = real_deliberate
    print("=" * 50)
    print(f"{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
