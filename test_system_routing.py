"""System page routing: the browser can turn routing on or off and pick the
deep and quick-reply models, with the same safeguards as the model picker.
Offline. Run: ./.venv/bin/python test_system_routing.py
"""
from pathlib import Path
from unittest.mock import Mock, patch
import os
import tempfile
import unittest

import yaml

import bootstrap
import local_ui

INSTALLED = ["qwen3:30b-a3b", "gemma3:4b", "qwen3.8:27b"]


class SystemRouting(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(model_name="qwen3:30b-a3b", base_model="gemma3:4b", inference_backend="ollama",
                        routing={"deep_model": "", "easy_model": "", "deep_threshold": 0.6})
        self.app = local_ui.App(self.cfg)
        self.enterContext(patch.object(bootstrap, "installed", return_value=list(INSTALLED)))
        self.enterContext(patch.dict(os.environ, OLLAMA_HOST="127.0.0.1:11434"))
        self.save = self.enterContext(patch("bootstrap.save_models"))
        self.save.side_effect = lambda *a, on_saved, routing: on_saved()

    def call(self, **body):
        return self.app.call(dict(action="routing", **body))

    def test_doctor_reports_routing_and_memory(self):
        with patch.object(bootstrap, "total_memory_gib", return_value=31.9):
            d = self.app.call({"action": "doctor"})
        self.assertEqual(d["routing"], {"deep_model": "", "easy_model": ""})
        self.assertEqual((d["memory_GiB"], d["routing_min_GiB"]), (32, 32))

    def test_turn_on_saves_and_applies_to_the_next_conversation(self):
        d = self.call(deep="qwen3.8:27b", easy="gemma3:4b", confirmed=True)
        self.save.assert_called_once_with(
            "qwen3:30b-a3b", "gemma3:4b", on_saved=self.app.finish,
            routing={"deep_model": "qwen3.8:27b", "easy_model": "gemma3:4b"})
        self.assertEqual(self.app.cfg["routing"]["deep_model"], "qwen3.8:27b")
        self.assertEqual(self.app.cfg["routing"]["deep_threshold"], 0.6, "other settings kept")
        self.assertEqual(d["routing"]["easy_model"], "gemma3:4b")

    def test_turn_off(self):
        self.app.cfg["routing"]["deep_model"] = "qwen3.8:27b"
        self.call(deep="", easy="", confirmed=True)
        self.assertEqual(self.app.cfg["routing"]["deep_model"], "")

    def test_an_open_conversation_needs_confirmation_and_then_ends(self):
        active = self.app.session = Mock()
        with self.assertRaisesRegex(ValueError, "End the current conversation"):
            self.call(deep="qwen3.8:27b", easy="")
        active.end.assert_not_called()
        self.save.assert_not_called()
        self.call(deep="qwen3.8:27b", easy="", confirmed=True)
        active.end.assert_called_once()

    def test_bad_choices_are_refused_without_saving(self):
        for body in (dict(deep="missing:1"), dict(deep="qwen3.8:27b", easy="missing"),
                     dict(deep="qwen3:30b-a3b"), dict(deep="qwen3.8:27b", easy="qwen3:30b-a3b"),
                     dict(deep=["qwen3.8:27b"])):
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.call(confirmed=True, **body)
        self.save.assert_not_called()


class BrowserHidesTheMarker(unittest.TestCase):
    def test_chat_reply_shown_without_the_emergent_tag(self):
        app = local_ui.App(dict(model_name="qwen3:30b-a3b", base_model="gemma3:4b",
                                inference_backend="ollama"))
        app.session = Mock()
        app.session.chat.return_value = "[EMERGENT: the clock says 3:52] Hello."
        with patch("recall.intent", return_value=None):
            shown = app.call({"action": "chat", "text": "hello"})
        self.assertEqual(shown, "the clock says 3:52 Hello.")


class SaveModelsRouting(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.yaml"
            path.write_text("model_name: qwen3:30b-a3b\nbase_model: gemma3:4b\ninference_backend: ollama\n"
                            "routing:\n  deep_model: ''\n  deep_threshold: 0.6\n")
            path.with_name("config.local.yaml").write_text("theme: aqua\n")
            bootstrap.save_models("qwen3:30b-a3b", "gemma3:4b", path,
                                  routing={"deep_model": "qwen3.8:27b", "easy_model": "gemma3:4b"})
            cfg = bootstrap.effective(path=path)
            self.assertEqual((cfg["routing"]["deep_model"], cfg["routing"]["deep_threshold"], cfg["theme"]),
                             ("qwen3.8:27b", 0.6, "aqua"))
            self.assertNotIn("previous_models", cfg, "the model pair did not change")
            bootstrap.save_models("qwen3:30b-a3b", "gemma3:4b", path, routing={"deep_model": ""})
            self.assertEqual(bootstrap.effective(path=path)["routing"]["easy_model"], "gemma3:4b")


if __name__ == "__main__":
    unittest.main(verbosity=1)
