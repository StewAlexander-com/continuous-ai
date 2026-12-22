#!/usr/bin/env python3
"""Tests for two-tier model routing (routing.py + ThreadSession.chat wrapper).

Mocks the model and critic, so no Ollama or DB is needed. Covers: the pure
difficulty score, routing OFF = unchanged behavior, fast turns graded exactly
once, a low grade adding a deep second look, :deep, and failure modes.
Run: ./.venv/bin/python test_routing.py
"""
import queue
import sys
import threading
import types
import uuid

if "ollama" not in sys.modules:
    sys.modules["ollama"] = types.ModuleType("ollama")

import tempfile
from pathlib import Path

import care
import routing
import session as S

# Never touch a real profile's care list from tests.
_CARE_FILE = Path(tempfile.mkdtemp()) / "care_cues.yaml"
care.personal_path = lambda: _CARE_FILE

FAST, DEEP = "fast:1", "deep:2"
MID = "why is that"          # score 0.2: fast, but uncertain enough to check


# ---------------------------------------------------------------- pure score
def test_short_plain_message_stays_fast():
    r = routing.choose("hi Aida", fast_model=FAST, deep_model=DEEP)
    assert (r.tier, r.model, r.trigger) == ("fast", FAST, "default"), r
    print("ok: a short plain message starts on the fast model")


def test_reasoning_cues_and_length_escalate_with_reasons():
    q = "Why does this fail? Compare the two designs and their trade-offs."
    r = routing.choose(q, fast_model=FAST, deep_model=DEEP)
    assert r.tier == "deep" and r.trigger == "score", r
    assert any("reasoning cues" in x for x in r.reasons), r.reasons
    one_cue = routing.choose("why is the sky blue", fast_model=FAST, deep_model=DEEP)
    assert one_cue.tier == "fast", "one cue alone should not leave the fast tier"
    long = routing.choose("x " * 900 + "explain", fast_model=FAST, deep_model=DEEP)
    assert any("long message" in x for x in long.reasons), long.reasons
    print("ok: several reasoning cues route deep, with the reasons recorded")


def test_attachment_and_manual_force_deep():
    assert routing.choose("summarize", fast_model=FAST, deep_model=DEEP,
                          attached=True).trigger == "attachment"
    assert routing.choose("hi", fast_model=FAST, deep_model=DEEP,
                          manual=True).trigger == "manual"
    assert routing.split_manual(":deep   why?") == ("why?", True)
    assert routing.split_manual(":DEEP") == ("", True)
    assert routing.split_manual(":deeply odd") == (":deeply odd", False)
    assert routing.split_manual("deep thoughts") == ("deep thoughts", False)
    print("ok: attachments and ':deep' force the deep model; ':deeply' is not a command")


def test_threshold_is_configurable():
    q = "why compare"
    assert routing.choose(q, fast_model=FAST, deep_model=DEEP, threshold=0.6).tier == "fast"
    assert routing.choose(q, fast_model=FAST, deep_model=DEEP, threshold=0.4).tier == "deep"
    print("ok: deep_threshold moves the cut-off")


# ------------------------------------------------------------ session wiring
class _Critic:
    def __init__(self, scores, noise=False):
        self.scores = list(scores)
        self.noise = noise
        self.graded = []

    def evaluate(self, user_query, model_response):
        self.graded.append(model_response)
        score = self.scores.pop(0) if self.scores else 0.9
        return types.SimpleNamespace(coherence=score, critic_backend="local",
                                     is_infrastructure_noise=self.noise)


class _MCM:
    def persona_facts(self):
        return []
    def promote_persona_fact(self, *a, **k):
        return "added"
    def promote_belief(self, *a, **k):
        return "added"


def _session(deep=DEEP, scores=(0.9,), noise=False):
    s = S.ThreadSession.__new__(S.ThreadSession)
    s.mcm = _MCM()
    s.critic = _Critic(scores, noise)
    s.model_name = FAST
    s.deep_model = deep
    s.route_deep_threshold = 0.6
    s.second_look_below = 0.5
    s.route_check_above = 0.2
    s.thread_id = str(uuid.uuid4())
    s._messages = [{"role": "system", "content": "SYS"}]
    s._critic_evals = []
    s._correction_count = 0
    s._memory_notices = []
    s._pending_correction = None
    s._critic_q = queue.Queue()
    s._critic_worker = None
    s._critic_lock = threading.Lock()
    s._history_window_turns = 6
    s.deliberation_enabled = False
    s.live_deliberation_enabled = False
    s.fresh = False
    s._buffer_critic_eval = lambda e: None
    s.events = []
    s._log_event = lambda name, data=None: s.events.append((name, data))
    s.calls = []
    s._log_model_call = lambda role, model, wait, dur: s.calls.append((role, model))
    return s


THINKS = []


def _models(replies, reject_think=False):
    """Fake ollama.chat: records the model of every call; reply text per model.
    THINKS records the think value each call carried (None = not sent)."""
    import ollama
    seen = []
    THINKS.clear()

    def chat(model, messages, stream=False, **kw):
        if reject_think and "think" in kw:
            raise RuntimeError("model does not support thinking")
        THINKS.append(kw.get("think"))
        seen.append(model)
        text = replies[model]
        if stream:
            return iter([{"message": {"content": t}} for t in text.split("|")])
        return {"message": {"content": text.replace("|", "")}}
    ollama.chat = chat
    return seen


def _events(s, name):
    return [d for n, d in s.events if n == name]


def test_routing_off_is_unchanged():
    seen = _models({FAST: "plain reply"})
    s = _session(deep=None)
    out = s.chat("Why compare trade-offs of designs? What if it breaks?")
    s._join_critic(timeout=5)
    assert out == "plain reply" and seen == [FAST], (out, seen)
    assert not _events(s, "route"), "routing off must not log route events"
    assert len(s._critic_evals) == 1, "background grade still happens exactly once"
    print("ok: with no deep_model configured, turns run exactly as before")


def test_same_model_twice_means_off():
    _models({FAST: "plain"})
    s = _session(deep=FAST)
    assert s._deep_model() is None
    print("ok: deep_model equal to model_name leaves routing off")


def test_fast_turn_good_grade_is_graded_once():
    seen = _models({FAST: "quick |answer"})
    s = _session(scores=[0.9])
    tokens = []
    out = s.chat(MID, on_token=tokens.append)
    s._join_critic(timeout=5)
    assert out == "quick answer" and seen == [FAST], (out, seen)
    assert s.critic.graded == ["quick answer"], "graded exactly once"
    assert len(s._critic_evals) == 1
    check = _events(s, "route_check")
    assert check and check[0]["second_look"] is False, check
    assert _events(s, "route")[0]["tier"] == "fast"
    print("ok: a well-graded fast reply stands; the one grade decides, nothing graded twice")


def test_low_grade_adds_deep_second_look():
    seen = _models({FAST: "shaky answer", DEEP: "careful |answer"})
    s = _session(scores=[0.2, 0.9])
    tokens = []
    out = s.chat(MID, on_token=tokens.append)
    s._join_critic(timeout=5)
    assert seen == [FAST, DEEP], seen
    assert out.startswith("shaky answer") and out.endswith("careful answer"), out
    assert "second look by deep:2" in out and "0.20" in out, out
    assert "".join(tokens).endswith("careful answer"), "second look streams too"
    assert s._messages[-1] == {"role": "assistant", "content": "careful answer"}, \
        "the conversation continues from the better answer"
    assert s.critic.graded == ["shaky answer", "careful answer"]
    assert ("chat_second_look", DEEP) in s.calls
    print("ok: a low grade streams a deep second look and the transcript keeps it")


def test_second_look_sees_the_same_context():
    import ollama
    _models({FAST: "shaky", DEEP: "better"})
    s = _session(scores=[0.1, 0.9])
    sent = {}
    orig = ollama.chat

    def spy(model, messages, stream=False, **kw):
        sent[model] = [m["content"] for m in messages]
        return orig(model, messages, stream=stream, **kw)
    ollama.chat = spy
    s.chat("why is the capital of peru there")
    s._join_critic(timeout=5)
    assert sent[DEEP] == sent[FAST], "deep model must see exactly the fast model's context"
    assert "shaky" not in " ".join(sent[DEEP]), "the weak reply is not fed back"
    print("ok: the second look answers from the same context, not from the weak reply")


def test_easy_turn_never_waits_for_a_grade():
    import time
    seen = _models({FAST: "hi!", DEEP: "unused"})
    s = _session(scores=[0.0])            # would trigger a second look if checked
    slow = s.critic.evaluate

    def evaluate(q, r):
        time.sleep(0.5)
        return slow(q, r)
    s.critic.evaluate = evaluate
    t0 = time.monotonic()
    out = s.chat("hello there")
    waited = time.monotonic() - t0
    assert out == "hi!" and seen == [FAST], (out, seen)
    assert waited < 0.3, f"an easy turn waited {waited:.2f}s for the critic"
    assert _events(s, "route")[0]["checked"] is False
    assert not _events(s, "route_check"), "no routing check on an easy turn"
    s._join_critic(timeout=5)
    assert len(s._critic_evals) == 1, "still graded once, in the background"
    print("ok: a plainly easy turn adds zero wait; it is graded in the background")


def test_uncertain_turn_is_checked():
    _models({FAST: "ok"})
    s = _session(scores=[0.9])
    s.chat(MID)
    assert _events(s, "route")[0]["checked"] is True
    assert _events(s, "route_check"), "an uncertain turn waits for its grade"
    print("ok: an uncertain fast turn is checked before it returns")


def test_easy_turn_skips_thinking():
    _models({FAST: "hi!"})
    s = _session()
    s.chat("hello there")
    assert THINKS == [False], THINKS
    assert _events(s, "route")[0]["think"] is False
    assert s._turn_think is True, "the dial resets after the turn"
    print("ok: a plainly easy turn answers without the thinking phase")


def test_easy_turn_streamed_also_skips_thinking():
    _models({FAST: "hi|!"})
    s = _session()
    s.chat("hello there", on_token=lambda t: None)
    assert THINKS == [False], THINKS
    print("ok: the streamed reply path also skips thinking on easy turns")


def test_uncertain_and_deep_turns_keep_thinking():
    _models({FAST: "ok", DEEP: "deep"})
    s = _session(scores=[0.9])
    s.chat(MID)
    s.chat(":deep hello")
    s._join_critic(timeout=5)
    assert THINKS == [None, None], THINKS
    print("ok: uncertain and deep turns keep the thinking phase")


def test_care_cue_turns_keep_thinking_and_are_checked():
    seen = _models({FAST: "careful", DEEP: "unused"})
    s = _session(scores=[0.9])
    s.chat("is this mole cancer")
    route = _events(s, "route")[0]
    assert route["tier"] == "fast" and route["checked"] is True and route["think"] is True, route
    assert any(r.startswith("care · health") for r in route["reasons"]), route
    assert THINKS == [None] and seen == [FAST]
    print("ok: a short high-stakes message keeps thinking on and waits for its grade")


def test_easy_think_setting_turns_it_back_on():
    _models({FAST: "hi"})
    s = _session()
    s.route_easy_think = True
    s.chat("hello there")
    assert THINKS == [None], THINKS
    print("ok: routing.easy_think: true keeps thinking on every turn")


def test_model_without_thinking_falls_back():
    _models({FAST: "plain"}, reject_think=True)
    s = _session()
    assert s.chat("hello there") == "plain"
    s2 = _session()
    _models({FAST: "pla|in"}, reject_think=True)
    assert s2.chat("hello there", on_token=lambda t: None) == "plain"
    print("ok: a model that rejects think=False still answers (retried without it)")


def test_care_commands_never_reach_the_model():
    seen = _models({FAST: "x"})
    s = _session()
    out = s.chat(":care add sublet legal")
    assert "added" in out and seen == [], (out, seen)
    assert ("sublet", "legal") in care.hits("can I sublet?")
    assert seen == [] and "removed" in s.chat(":care remove sublet")
    off = _session(deep=None)
    assert off.chat(":care").startswith("[care:"), "works with routing off too"
    print("ok: :care commands are handled by the runtime, never sent to the model")


LEAK = "Okay, the user says hi. Keep it brief, no dispositions.\n</think>\n\nHi. Ready when you are."


def test_leaked_reasoning_never_reaches_the_reply_or_transcript():
    _models({FAST: LEAK})
    s = _session()
    out = s.chat("hello there")
    assert out == "Hi. Ready when you are.", out
    assert s._messages[-1]["content"] == "Hi. Ready when you are."
    print("ok: reasoning a model writes into its reply is stripped before anyone sees it")


def test_leaked_reasoning_is_hidden_while_streaming():
    toks = "Okay, the user says hi.|\n</thi|nk>\n\n|Hi. |Ready."
    _models({FAST: toks})
    s = _session()
    shown = []
    out = s.chat("hello there", on_token=shown.append)
    assert "".join(shown) == "Hi. Ready.", shown
    assert out == "Hi. Ready.", out
    print("ok: streamed reasoning is held back, even when </think> is split across tokens")


def test_ordinary_streamed_reply_still_shows_on_easy_turns():
    _models({FAST: "Hi |there!"})
    s = _session()
    shown = []
    s.chat("hello there", on_token=shown.append)
    assert "".join(shown) == "Hi there!", shown
    print("ok: an easy reply with no leak still reaches the screen in full")


def _sent_user_turns(model_name, prompt, scores=(0.9,)):
    import ollama
    sent = []
    _models({model_name: "fine", DEEP: "deep"})
    orig = ollama.chat

    def spy(model, messages, stream=False, **kw):
        sent.append(messages[-1]["content"])
        return orig(model, messages, stream=stream, **kw)
    ollama.chat = spy
    s = _session(scores=scores)
    s.model_name = model_name
    s.chat(prompt)
    s._join_critic(timeout=5)
    return s, sent


def test_qwen3_hybrid_gets_its_soft_switch_on_easy_turns_only():
    s, sent = _sent_user_turns("qwen3:30b-a3b", "hello there")
    assert sent == ["hello there\n/no_think"], sent
    assert s._messages[-2]["content"] == "hello there", "the transcript keeps the user's words"
    _, sent = _sent_user_turns("qwen3:30b-a3b", MID)
    assert sent == [MID], "a checked turn keeps thinking and gets no switch"
    _, sent = _sent_user_turns("qwen3.8:27b", "hello there")
    assert sent == ["hello there"], "models outside no_think_models get no switch"
    print("ok: Qwen 3 hybrids get '/no_think' on easy turns only, never stored")


def test_reply_stats_show_where_the_time_went():
    import ollama
    s = _session()

    def chat(model, messages, stream=False, **kw):
        chunks = [{"message": {"content": "", "thinking": "hmm, a greeting"}},
                  {"message": {"content": "Hi."}},
                  {"message": {"content": ""}, "done": True, "prompt_eval_count": 4100,
                   "prompt_eval_duration": 9_500_000_000, "eval_count": 3,
                   "eval_duration": 60_000_000, "load_duration": 1_000_000}]
        return iter(chunks) if stream else chunks[-1] | {"message": {"content": "Hi."}}
    ollama.chat = chat
    s.chat("hello there", on_token=lambda t: None)
    st = _events(s, "reply_stats")[0]
    assert st["prompt_tokens"] == 4100 and st["prompt_s"] == 9.5, st
    assert st["output_tokens"] == 3 and st["output_s"] == 0.06, st
    assert st["thinking_chars"] == len("hmm, a greeting") and st["leaked_chars"] == 0, st
    assert st["think"] is False
    print("ok: each reply logs prompt-reading vs writing time and any reasoning")


EASY = "gemma3:4b"


def test_easy_turn_goes_to_the_easy_model_and_says_so():
    seen = _models({FAST: "unused", EASY: "Hi!"})
    s = _session()
    s.route_easy_model = EASY
    out = s.chat("hello there")
    assert seen == [EASY], seen
    assert out == "Hi!", "no receipt by default"
    assert THINKS == [None], "the easy model gets no think switch"
    route = _events(s, "route")[0]
    assert route["tier"] == "easy" and route["model"] == EASY, route
    assert s._messages[-1]["content"] == "Hi!", "the receipt is not stored as her words"
    assert ("chat", EASY) in s.calls, "timing log names the easy model"
    assert s._turn_model is None and s._turn_think is True
    print("ok: a plainly easy turn is answered by the easy model and logged")


def test_easy_model_never_takes_uncertain_care_or_deep_turns():
    seen = _models({FAST: "fast", EASY: "easy", DEEP: "deep"})
    s = _session(scores=[0.9, 0.9])
    s.route_easy_model = EASY
    s.chat(MID)
    s.chat("is this mole cancer")
    s.chat(":deep hello")
    s._join_critic(timeout=5)
    assert seen == [FAST, FAST, DEEP], seen
    print("ok: uncertain, care-cue and deep turns never go to the easy model")


def test_easy_model_off_or_same_as_chat_model():
    seen = _models({FAST: "hi"})
    s = _session()
    s.route_easy_model = FAST
    s.chat("hello there")
    assert seen == [FAST] and THINKS == [False], (seen, THINKS)
    s2 = _session()
    s2.route_easy_model = None
    _models({FAST: "hi"})
    s2.chat("hello there")
    assert THINKS == [False]
    print("ok: with no separate easy model, easy turns use the chat model without thinking")


def test_easy_note_can_be_turned_on():
    _models({EASY: "Hi!"})
    s = _session()
    s.route_easy_model = EASY
    s.route_easy_note = True
    assert s.chat("hello there") == "Hi!\n\n[route: quick reply · gemma3:4b]"
    print("ok: routing.easy_note: true shows the quick-reply receipt")


def test_config_wires_routing_and_aligns_the_shared_critic_context():
    import types
    import critic
    import seedling
    critic.NUM_CTX = 2048
    s = types.SimpleNamespace()
    seedling.apply_routing_config(s, {
        "base_model": "gemma3:4b", "chat_options": {"num_ctx": 8192},
        "routing": {"deep_model": "qwen3.8:27b", "easy_model": "gemma3:4b"}})
    assert s.deep_model == "qwen3.8:27b" and s.route_easy_model == "gemma3:4b"
    assert critic.NUM_CTX == 8192, "easy replies and grades share one loaded copy"
    critic.NUM_CTX = 2048
    seedling.apply_routing_config(s, {
        "base_model": "gemma3:4b", "chat_options": {"num_ctx": 8192},
        "routing": {"deep_model": "qwen3.8:27b", "easy_model": "llama3.2"}})
    assert critic.NUM_CTX == 2048, "a different easy model leaves the critic alone"
    seedling.apply_routing_config(s, {"routing": {}})
    assert s.deep_model is None and s.route_easy_model is None and critic.NUM_CTX == 2048
    print("ok: config wiring, and the critic context follows only a shared easy model")


def _installed(s, names):
    """Give the session an Ollama backend whose model list is `names`."""
    from llm import OllamaBackend
    backend = OllamaBackend()
    backend.list_models = lambda: list(names)
    s.llm = backend


def test_missing_easy_model_falls_back_to_the_fast_model_once_noted():
    seen = _models({FAST: "hi", EASY: "unused"})
    s = _session()
    s.route_easy_model = EASY
    _installed(s, [FAST, DEEP])
    first = s.chat("hello there")
    second = s.chat("hello again")
    assert seen == [FAST, FAST], seen
    assert "gemma3:4b is not installed" in first and "ollama pull gemma3:4b" in first, first
    assert second == "hi", "the notice is shown once per session"
    assert THINKS == [False, False], "the fallback still skips thinking on easy turns"
    fb = _events(s, "route_fallback")
    assert len(fb) == 2 and fb[0]["tier"] == "easy" and fb[0]["reason"] == "not installed"
    assert s._messages[-3]["content"] == "hi", "the notice is not stored as her words"
    print("ok: a missing easy model never breaks a greeting; the fast model answers, noted once")


def test_missing_deep_model_answers_fast_checked_and_says_so():
    seen = _models({FAST: "careful answer", DEEP: "unused"})
    s = _session(scores=[0.9])
    _installed(s, [FAST])
    out = s.chat("Why does it fail? Compare the designs and their trade-offs.")
    s._join_critic(timeout=5)
    assert seen == [FAST], seen
    assert "deep model deep:2 is not installed" in out, out
    route = _events(s, "route")[0]
    assert route["tier"] == "fast" and route["checked"] is True and route["think"] is True, route
    assert "deep model not installed" in route["reasons"]
    print("ok: a missing deep model is replaced by the fast model, thinking and graded")


def test_manual_deep_without_the_model_always_explains():
    seen = _models({FAST: "fast answer"})
    s = _session(scores=[0.9, 0.9])
    _installed(s, [FAST])
    a = s.chat(":deep hello")
    b = s.chat(":deep hello again")
    s._join_critic(timeout=5)
    assert seen == [FAST, FAST], seen
    assert "not installed" in a and "not installed" in b, (a, b)
    print("ok: ':deep' with no deep model explains every time it is asked")


def test_no_second_look_without_a_deep_model():
    seen = _models({FAST: "shaky"})
    s = _session(scores=[0.1])
    _installed(s, [FAST])
    out = s.chat(MID)
    assert seen == [FAST] and "second look" not in out, (seen, out)
    assert _events(s, "route_check")[0]["second_look"] is True, "the low grade is still logged"
    print("ok: a low grade with no deep model installed keeps the reply and logs the grade")


def test_unknown_model_list_never_blocks_routing():
    seen = _models({EASY: "hi"})
    s = _session()
    s.route_easy_model = EASY
    _installed(s, [])
    assert s.chat("hello there") == "hi" and seen == [EASY]
    print("ok: when the model list is unavailable, routing proceeds as configured")


def test_every_marker_form_is_normalized_and_never_displayed():
    cases = {
        "[EMERGENT: the clock says 3:52] Hi there.": "[EMERGENT] the clock says 3:52 Hi there.",
        "[emergent:odd] ok": "[EMERGENT] odd ok",
        "EMERGENT: something odd\nHello.": "[EMERGENT] something odd\nHello.",
        "[EMERGENT] already fine": "[EMERGENT] already fine",
        "an emergent property of systems": "an emergent property of systems",
    }
    for raw, want in cases.items():
        assert S.normalize_emergent_markers(raw) == want, (raw, S.normalize_emergent_markers(raw))
        shown = S.strip_emergent_markers_for_display(raw)
        assert "EMERGENT" not in shown.upper() or "emergent property" in shown, shown
    assert S.extract_emergent_detail(S.normalize_emergent_markers(
        "[EMERGENT: the user renamed me] Hi")).startswith("the user renamed me")
    print("ok: every marker form models write is normalized, kept for review, and hidden")


def test_streamed_bracketed_marker_is_hidden():
    shown = []
    f = S._EmergentStreamFilter(shown.append)
    for tok in ["Hi. [EMERG", "ENT: odd ", "thing] ", "Bye."]:
        f(tok)
    f.flush()
    assert "".join(shown) == "Hi. odd thing Bye.", "".join(shown)
    shown2 = []
    f2 = S._EmergentStreamFilter(shown2.append)
    for tok in ["[EMER", "GENT] note", "\nHello [x]"]:
        f2(tok)
    f2.flush()
    assert "".join(shown2) == "note\nHello [x]", "".join(shown2)
    print("ok: streamed [EMERGENT: ...] loses its tag and closing bracket, other brackets kept")


def test_stored_reply_keeps_a_canonical_marker():
    _models({EASY: "[EMERGENT: odd] Hi!"})
    s = _session()
    s.route_easy_model = EASY
    s.chat("hello there")
    assert s._messages[-1]["content"] == "[EMERGENT] odd Hi!", s._messages[-1]
    print("ok: the transcript stores the marker in the form session-end review reads")


def test_easy_replies_get_the_honesty_note_and_others_do_not():
    import ollama
    sent = []
    _models({EASY: "Hi!", FAST: "ok"})
    orig = ollama.chat

    def spy(model, messages, stream=False, **kw):
        sent.append((model, messages[-1]["content"]))
        return orig(model, messages, stream=stream, **kw)
    ollama.chat = spy
    s = _session(scores=[0.9])
    s.route_easy_model = EASY
    s.chat("hello there")
    s.chat(MID)
    s._join_critic(timeout=5)
    (m1, easy_msg), (m2, fast_msg) = sent
    assert m1 == EASY and easy_msg.startswith("hello there\n[Runtime note for this quick reply")
    assert "how long this session has lasted" in easy_msg
    assert m2 == FAST and fast_msg == MID, "only the easy model gets the note"
    assert s._messages[1]["content"] == "hello there", "the transcript keeps the user's words"
    s2 = _session()
    s2.route_easy_model = EASY
    s2.route_easy_hint = ""
    sent.clear()
    s2.chat("hello there")
    assert sent[-1][1] == "hello there", "easy_hint: '' sends no note"
    print("ok: quick replies carry the honesty note (sent copy only); other turns do not")


def test_manual_deep_uses_deep_model_and_says_so():
    seen = _models({DEEP: "deep reply"})
    s = _session()
    out = s.chat(":deep hello there")
    s._join_critic(timeout=5)
    assert seen == [DEEP], seen
    assert out.startswith("deep reply") and "[route: deep model deep:2" in out, out
    assert s._messages[-2]["content"] == "hello there", "the ':deep' prefix is not sent"
    assert ("chat", DEEP) in s.calls, "timing log names the routed model"
    assert len(s._critic_evals) == 1, "deep replies are graded in the background as usual"
    assert s._turn_model is None
    print("ok: ':deep' answers with the deep model, labels it, logs it")


def test_deep_turn_streams_from_the_deep_model():
    seen = _models({DEEP: "deep |streamed"})
    s = _session()
    tokens = []
    out = s.chat(":deep hello there", on_token=tokens.append)
    s._join_critic(timeout=5)
    assert seen == [DEEP], seen
    assert "".join(tokens).startswith("deep streamed"), tokens
    assert out.startswith("deep streamed"), out
    print("ok: a streamed deep turn is generated by the deep model")


def test_manual_deep_without_deep_model_explains():
    seen = _models({FAST: "x"})
    s = _session(deep=None)
    out = s.chat(":deep why")
    assert seen == [] and "no deep model is configured" in out, (seen, out)
    assert "usage" in _session().chat(":deep   ")
    print("ok: ':deep' without a deep model explains how to set one")


def test_failed_grade_is_not_evidence():
    seen = _models({FAST: "fine", DEEP: "unused"})
    s = _session(scores=[0.0], noise=True)
    out = s.chat(MID)
    assert out == "fine" and seen == [FAST], (out, seen)
    print("ok: an infrastructure-noise grade never triggers a second look")


def test_check_grade_error_falls_back_to_background_grade():
    _models({FAST: "fine"})
    s = _session()
    calls = {"n": 0}
    real = s.critic.evaluate

    def flaky(q, r):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("critic hiccup")
        return real(q, r)
    s.critic.evaluate = flaky
    out = s.chat(MID)
    s._join_critic(timeout=5)
    assert out == "fine", out
    assert len(s._critic_evals) == 1, "the reply is still graded once, in the background"
    print("ok: if the routing check's grade errors, the normal background grade still runs")


def test_second_look_failure_keeps_quick_reply():
    import ollama
    _models({FAST: "quick"})
    s = _session(scores=[0.1])
    orig = ollama.chat

    def chat(model, messages, stream=False, **kw):
        if model == DEEP:
            raise RuntimeError("deep model not installed")
        return orig(model, messages, stream=stream, **kw)
    ollama.chat = chat
    out = s.chat(MID)
    assert out.startswith("quick") and "second look unavailable" in out, out
    assert s._messages[-1]["content"] == "quick"
    assert s._hold_critic is False and s._turn_model is None
    print("ok: if the deep model fails, the quick reply stands and says so")


def test_turn_state_resets_after_an_exception():
    import ollama
    s = _session()

    def boom(*a, **k):
        raise RuntimeError("backend down")
    ollama.chat = boom
    try:
        s.chat(":deep hello")
    except Exception:
        pass
    assert s._turn_model is None and s._hold_critic is False
    print("ok: a failed turn never leaves the deep model or held grade behind")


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
