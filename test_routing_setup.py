"""Routing in upgrades and setup: settings carried as the user's own choices,
routing models checked with a download offer, and setup choice 2b.
Offline: no models, no network. Run: ./.venv/bin/python test_routing_setup.py
"""
from pathlib import Path
from unittest.mock import patch
import io
import contextlib
import tempfile
import unittest

import yaml

import bootstrap
import upgrade

NEW_DEFAULTS = """model_name: original
base_model: small
inference_backend: ollama
routing:
  deep_model: ""
  deep_threshold: 0.6
  easy_model: ""
"""


class UpgradeCarriesRouting(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.old, self.new = Path(tmp.name) / "Old Aida", Path(tmp.name) / "New Aida"
        for folder in (self.old, self.new):
            folder.mkdir()
            (folder / "seedling.py").write_text("raise RuntimeError('never run old code')")
        (self.old / "config.yaml").write_text(NEW_DEFAULTS)
        (self.new / "config.yaml").write_text(NEW_DEFAULTS)

    def local(self, text):
        (self.old / "config.local.yaml").write_text(text)

    def test_users_routing_choices_survive_an_upgrade(self):
        self.local("model_name: qwen3:30b-a3b\nrouting:\n  deep_model: qwen3.8:27b\n"
                   "  easy_model: gemma3:4b\n")
        preview = upgrade.plan(self.old, self.new)
        self.assertEqual(preview.settings["routing"],
                         {"deep_model": "qwen3.8:27b", "easy_model": "gemma3:4b"})
        upgrade.apply(preview)
        cfg = bootstrap.effective(path=self.new / "config.yaml")
        self.assertEqual(cfg["routing"]["deep_model"], "qwen3.8:27b")
        self.assertEqual(cfg["routing"]["deep_threshold"], 0.6, "new defaults still apply")
        local = yaml.safe_load((self.new / "config.local.yaml").read_text())
        self.assertNotIn("deep_threshold", local["routing"], "defaults are not frozen in")

    def test_routing_at_the_defaults_is_not_copied(self):
        self.local("model_name: chosen\n")
        self.assertNotIn("routing", upgrade.plan(self.old, self.new).settings)

    def test_a_changed_default_in_the_old_base_file_is_carried(self):
        (self.old / "config.yaml").write_text(NEW_DEFAULTS.replace("0.6", "0.5"))
        self.assertEqual(upgrade.plan(self.old, self.new).settings["routing"],
                         {"deep_threshold": 0.5})

    def test_older_release_without_routing(self):
        (self.old / "config.yaml").write_text("model_name: original\nbase_model: small\n")
        self.assertNotIn("routing", upgrade.plan(self.old, self.new).settings)

    def test_malformed_routing_stops_the_preview(self):
        for bad in ("routing: [qwen3.8:27b]\n", "routing:\n  deep_model: -rm\n",
                    "routing:\n  easy_model: two words\n"):
            self.local("model_name: chosen\n" + bad)
            with self.assertRaisesRegex(ValueError, "routing"):
                upgrade.plan(self.old, self.new)


class SetupChecksRoutingModels(unittest.TestCase):
    cfg = dict(model_name="qwen3:30b-a3b", base_model="gemma3:4b", inference_backend="ollama",
               routing={"deep_model": "qwen3.8:27b", "easy_model": "gemma3:4b"})

    def run_ensure(self, names, tty, answer="n"):
        out = io.StringIO()
        with patch("subprocess.run") as pull, patch("sys.stdin.isatty", return_value=tty), \
                patch("builtins.input", return_value=answer), contextlib.redirect_stdout(out):
            bootstrap.ensure_routing_models(self.cfg["routing"], names, self.cfg)
        return pull, out.getvalue()

    def test_missing_deep_model_is_offered_and_declining_continues(self):
        pull, out = self.run_ensure(["qwen3:30b-a3b", "gemma3:4b"], tty=True, answer="n")
        pull.assert_not_called()
        self.assertIn("qwen3.8:27b is not installed", out)
        self.assertIn("uses qwen3:30b-a3b", out)

    def test_accepting_downloads_it(self):
        pull, _ = self.run_ensure(["qwen3:30b-a3b", "gemma3:4b"], tty=True, answer="y")
        pull.assert_called_once_with(["ollama", "pull", "qwen3.8:27b"], check=True)

    def test_no_terminal_never_downloads(self):
        pull, out = self.run_ensure([], tty=False)
        pull.assert_not_called()
        self.assertIn("Not downloaded", out)

    def test_installed_or_routing_off_is_silent(self):
        pull, out = self.run_ensure(["qwen3:30b-a3b", "gemma3:4b", "qwen3.8:27b"], tty=True)
        self.assertEqual(out, "")
        with patch("subprocess.run") as pull2:
            bootstrap.ensure_routing_models({"deep_model": "", "easy_model": "x"}, [], self.cfg)
        pull2.assert_not_called()


class SetupChoice2b(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg_path = Path(tmp.name) / "config.yaml"
        self.cfg_path.write_text(NEW_DEFAULTS)

    def choose(self, answer, memory_gib):
        names = ["qwen3:30b-a3b", "gemma3:4b", "qwen3.8:27b", "original", "small"]
        cfg = bootstrap.effective(path=self.cfg_path)
        out = io.StringIO()
        with patch.object(bootstrap, "installed", return_value=names), \
                patch.object(bootstrap, "total_memory_gib", return_value=memory_gib), \
                patch.object(bootstrap, "diagnostics", return_value=dict(available_RAM_GiB=20, free_GiB=99)), \
                patch("builtins.input", return_value=answer), \
                patch.object(bootstrap, "save_models") as save, contextlib.redirect_stdout(out):
            bootstrap.prepare(cfg, True)
        return save, out.getvalue()

    def test_2b_turns_routing_on(self):
        save, out = self.choose("2b", 32)
        self.assertIn("2b Standard with routing", out)
        save.assert_called_once_with("qwen3:30b-a3b", "gemma3:4b",
                                     routing={"deep_model": "qwen3.8:27b", "easy_model": "gemma3:4b"})

    def test_2b_is_not_offered_on_smaller_machines(self):
        with self.assertRaisesRegex(ValueError, "Cancelled"):
            self.choose("2b", 16)

    def test_menu_shows_routing_status(self):
        _, out = self.choose("2", 64)
        self.assertIn("Routing: off", out)

    def test_setup_offers_a_missing_deep_model_after_2b(self):
        names = ["qwen3:30b-a3b", "gemma3:4b"]
        cfg = bootstrap.effective(path=self.cfg_path)
        out = io.StringIO()
        with patch.object(bootstrap, "installed", return_value=names), \
                patch.object(bootstrap, "total_memory_gib", return_value=32), \
                patch.object(bootstrap, "diagnostics", return_value=dict(available_RAM_GiB=20, free_GiB=99)), \
                patch("builtins.input", side_effect=["2b", "n"]), patch("sys.stdin.isatty", return_value=True), \
                patch("subprocess.run") as pull, patch.object(bootstrap, "save_models") as save, \
                contextlib.redirect_stdout(out):
            bootstrap.prepare(cfg, True)
        pull.assert_not_called()
        self.assertIn("qwen3.8:27b is not installed", out.getvalue())
        save.assert_called_once()
        print_ok = "setup checks routing models and saves even when the download is declined"
        self.assertTrue(print_ok)

    def test_save_models_merges_routing(self):
        bootstrap.save_models("qwen3:30b-a3b", "gemma3:4b", self.cfg_path,
                              routing={"deep_model": "qwen3.8:27b", "easy_model": "gemma3:4b"})
        cfg = bootstrap.effective(path=self.cfg_path)
        self.assertEqual(cfg["routing"]["deep_model"], "qwen3.8:27b")
        self.assertEqual(cfg["routing"]["deep_threshold"], 0.6)
        bootstrap.save_models("llama3.2", "llama3.2", self.cfg_path)
        self.assertEqual(bootstrap.effective(path=self.cfg_path)["routing"]["deep_model"],
                         "qwen3.8:27b", "changing models without routing leaves routing alone")


if __name__ == "__main__":
    unittest.main(verbosity=1)
