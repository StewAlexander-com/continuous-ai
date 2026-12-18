"""Browser speech contract: no audible playback or model downloads in CI."""
import base64
import os
from types import SimpleNamespace
from unittest.mock import Mock, patch

import local_ui
import voicelayer as v


def denied(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("expected rejection")


def main():
    app = local_ui.App({"tts_engine":"kokoro", "tts_voice":"af_kore"})
    session = SimpleNamespace(chat=Mock(return_value="Hello!"), end=Mock(),
                              _messages=[{"role":"user","content":"Hi"}],
                              speak_bias=True, speak_lead_sentences=1)
    app.session = session

    def send(text, **kw):
        return app.call(dict(action="chat", voiceUI=True, text=text, **kw))

    assert not send("Hi")["clip"]
    with patch.object(v, "say_available", return_value=False), \
         patch.object(v, "kokoro_available", return_value=False):
        denied(lambda: send("speak again"))
        assert not app.prefs["enabled"]
    with patch.dict(os.environ, AIDA_VOICE="0"):
        denied(lambda: send(":voice on"))
    with patch.object(v, "say_available", return_value=False), \
         patch.object(v, "kokoro_available", return_value=True), \
         patch.object(v, "render_wav", return_value=(b"fixture","Kokoro")) as render:
        session.chat.reset_mock()
        assert send("speak again")["enabled"]
        assert send(":voice chatty")["mode"]=="chatty"
        assert send(":voice terse")["mode"]=="terse"
        assert send(":voice normal")["mode"]=="normal"
        session.chat.assert_not_called()
        clip = send("Hi")["clip"]
        assert clip
        assert app.audio(clip)["engine"]=="Kokoro"
        render.assert_called_once_with("Hello!",app.cfg)
        assert not send("go silent")["enabled"]
        denied(lambda:app.audio(clip))
        send("voice on")
        for line in ("[memory: saved fact]", "See https://example.org", "Try `code`.", "ID 654321"):
            session.chat.return_value=line
            reply=send("Explain")
            assert not reply["clip"] and reply["text"]==line
        session.chat.return_value="Hello!"
        session._messages=[{"role":"user","content":"Explain this policy."}]
        session._last_caution_report=SimpleNamespace(band=2)
        assert not send("Explain")["clip"]
        session._last_caution_report=None
        previous=send("Explain")["clip"]
        assert previous
        assert not send("Read this", filename="note.txt",file=base64.b64encode(b"test").decode())["clip"]
        denied(lambda:app.audio(previous))
        assert not send("Tell me more")["clip"]
        app.finish()
        assert not app.has_document
        app.session=session
        new=send("Hello!")["clip"]
        app.audio(new)
        send(":quiet")
        assert not send("Hello!")["clip"]
        denied(lambda:app.audio(new))
        assert render.call_count==2
    print("[PASS] local browser voice: opt-outs, commands, replay, routing, document context and mute")


if __name__=="__main__":
    with patch.dict(os.environ,AIDA_VOICE="1"):
        main()
