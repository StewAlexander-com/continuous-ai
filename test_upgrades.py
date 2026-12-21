"""Offline upgrade and local model controls, using disposable installations."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import os
import subprocess
import sys
import tempfile
import unittest

from filelock import FileLock
import yaml

import bootstrap
import local_ui
import model_setup
import upgrade


class Upgrade(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.old = Path(tmp.name)/"Old Aida"
        self.new = Path(tmp.name)/"New Aida"
        for folder in (self.old, self.new):
            folder.mkdir()
            (folder/"seedling.py").write_text("raise RuntimeError('never run old code')")
            (folder/"config.yaml").write_text(
                "model_name: original\nbase_model: small\ninference_backend: ollama\n")
        (self.old/"config.local.yaml").write_text("model_name: chosen\ntheme: bright\n")
        (self.old/"logs").mkdir()
        (self.old/"logs"/"history.jsonl").write_text("sample history")
        (self.old/".env").write_text("do not copy")

    def test_real_database_named_profile_and_settings(self):
        for folder in (".seedling_db", ".aida-profiles/family"):
            db = self.old/folder
            db.mkdir(parents=True)
            subprocess.run([sys.executable, "-B", "-c", """
import storage, schemas
storage.init_db()
s = schemas.ContextState()
s.persona.add_or_reinforce('Prefer summaries', 'preference', 'synthetic')
storage.save_context_state(s)
"""], env=dict(os.environ, SEEDLING_DB_PATH=str(db)), check=True)
        preview = upgrade.plan(self.old, self.new)
        self.assertEqual(len(preview.profiles), 2)
        upgrade.apply(preview)
        for rel in preview.files:
            self.assertEqual((self.new/rel).read_bytes(), (self.old/rel).read_bytes())
        self.assertFalse((self.new/".env").exists())
        config = bootstrap.effective(path=self.new/"config.yaml")
        self.assertEqual((config["model_name"], config["base_model"], config["theme"]),
                         ("chosen", "small", "bright"))
        with self.assertRaisesRegex(ValueError, "fresh ZIP"):
            upgrade.plan(self.old, self.new)

    def test_preview_cancellation_and_custom_profile(self):
        with patch.dict(os.environ, SEEDLING_DB_PATH=""), patch("builtins.input",return_value="n"):
            upgrade.run(self.new, self.old, dry_run=True)
            with self.assertRaisesRegex(ValueError,"cancelled"):
                upgrade.run(self.new, self.old)
        with patch.dict(os.environ, SEEDLING_DB_PATH="elsewhere"), self.assertRaisesRegex(ValueError, "custom"):
            upgrade.run(self.new, self.old)
        self.assertFalse((self.new/"logs").exists())

    def test_overlap_changes_and_busy_sources(self):
        with self.assertRaisesRegex(ValueError, "separate"):
            upgrade.plan(self.old,self.old)
        preview = upgrade.plan(self.old, self.new)
        with FileLock(str(self.old/".seedling_db.lock")), self.assertRaisesRegex(ValueError, "Close"):
            upgrade.apply(preview)
        (self.old/"logs"/"new-file").touch()
        with self.assertRaisesRegex(ValueError,"changed"):
            upgrade.apply(preview)
        self.assertFalse((self.new/"config.local.yaml").exists())

    def test_invalid_database_and_rollback(self):
        db = self.old/".seedling_db"
        db.mkdir()
        (db/"broken").write_bytes(b"broken")
        preview = upgrade.plan(self.old, self.new)
        with self.assertRaisesRegex(ValueError, "validate"):
            upgrade.apply(preview)
        self.assertFalse((self.new/".seedling_db").exists())
        rename = Path.rename
        def fail_at_end(path, target):
            if target == preview.target/"config.local.yaml":
                raise OSError("interrupted")
            return rename(path, target)
        with patch.object(upgrade, "_validate"), patch.object(Path, "rename", fail_at_end), self.assertRaises(OSError):
            upgrade.apply(preview)
        self.assertFalse((self.new/"logs").exists())
        self.assertFalse((self.new/".seedling_db").exists())
        self.assertTrue((self.old/"logs"/"history.jsonl").exists())

    def test_reject_link(self):
        try:
            (self.old/"logs"/"link").symlink_to(self.old/".env")
        except OSError:
            self.skipTest("symlink creation unavailable")
        with self.assertRaisesRegex(ValueError, "link"):
            upgrade.plan(self.old, self.new)


class Models(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(model_name="old", base_model="review", inference_backend="ollama")
        self.app = local_ui.App(self.cfg)
        self.enterContext(patch.object(bootstrap, "installed", return_value=["old:latest", "review", "new"]))
        self.enterContext(patch.dict(os.environ, OLLAMA_HOST="127.0.0.1:11434"))

    def test_previous_pair_persists_and_restores(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"config.yaml"
            path.write_text(yaml.safe_dump(self.cfg))
            local = path.with_name("config.local.yaml")
            local.write_text("theme: aqua\n")
            bootstrap.save_models("new", "new", path)
            saved = bootstrap.effective(path=path)
            self.assertEqual(saved["previous_models"], ["old", "review"])
            bootstrap.save_models(*saved["previous_models"], path=path)
            restored = bootstrap.effective(path=path)
            self.assertEqual(restored["previous_models"], ["new","new"])
            self.assertEqual(restored["theme"], "aqua")
            self.assertEqual(restored["model_name"], "old")

    def test_probe_is_isolated_and_switch_requires_confirmation(self):
        active = self.app.session = Mock()
        pair = dict(chat="new", review="new")
        with patch("llm.create_backend_from_config") as builder, patch("bootstrap.save_models") as save:
            backend = builder.return_value
            backend.chat.return_value = {"message":{"content":"Ready"}}
            self.app.call(dict(action="model-test", **pair))
            backend.chat.assert_called_once()
            messages = backend.chat.call_args.kwargs["messages"]
            self.assertEqual(len(messages), 1)
            self.assertIn("Ready", messages[0]["content"])
            with self.assertRaises(ValueError):
                self.app.call(dict(action="models", **pair))
            with self.assertRaises(ValueError):
                self.app.call(dict(action="models", chat="missing", review="new", confirmed=True))
            self.assertIs(active, self.app.session)
            active.end.assert_not_called()
            save.assert_not_called()
            save.side_effect = lambda *args, on_saved: on_saved()
            self.app.call(dict(action="models", confirmed=True, **pair))
            save.assert_called_once_with("new", "new", on_saved=self.app.finish)
            active.end.assert_called_once()
            self.assertEqual(self.app.cfg["model_name"], "new")

    def test_explicit_download_only_and_no_replacement(self):
        for name in ("old", "old:latest", "example.org/foo", "a:cloud", "-x", "https://example", ""):
            with self.subTest(name=name),self.assertRaises(ValueError):
                model_setup.download_name(self.cfg,dict(name=name,confirmed=True))
        with self.assertRaises(ValueError):
            model_setup.download_name(self.cfg,dict(name="new-tag"))
        with patch.dict(os.environ, OLLAMA_HOST="https://example.org"), self.assertRaises(ValueError):
            model_setup.download_name(self.cfg,dict(name="new-tag",confirmed=True))
        self.assertEqual(model_setup.download_name(self.cfg,dict(name="new-tag:4b",confirmed=True)),"new-tag:4b")

    def test_download_progress_cancel_and_failure(self):
        job = model_setup.Download("new-tag")
        def stream():
            yield SimpleNamespace(status="downloading",completed=4,total=10)
            self.assertEqual(job.state["completed"],4)
            yield SimpleNamespace(status="success",completed=None,total=None)
        with patch("ollama.Client") as client:
            client.return_value.pull.return_value=stream()
            job.run()
            self.assertTrue(job.state["done"])
            self.assertFalse(job.state["error"])
            job=model_setup.Download("another")
            job.stop.set()
            client.return_value.pull.return_value=stream()
            job.run()
            self.assertIn("stopped", job.state["error"])
            client.return_value.pull.side_effect=OSError("offline")
            job=model_setup.Download("failed")
            job.run()
            self.assertIn("failed",job.state["error"])


if __name__ == "__main__":
    unittest.main()
