"""Offline fault injection for disposable installations. Run with unittest -v."""
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import errno
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from filelock import FileLock
import bootstrap
import local_ui
import model_setup
import upgrade as up


# Use a real child process. An exception would still run cleanup handlers.
CRASH = """
from pathlib import Path
import os, sys, upgrade
preview = upgrade.plan(sys.argv[1], sys.argv[2])
rename = Path.rename
def crash(path, dest):
    result = rename(path, dest)
    if (dest == preview.target / sys.argv[3] or
            (sys.argv[3] == "commit" and path == preview.target / upgrade.PENDING)):
        os._exit(73)
    return result
Path.rename = crash
upgrade.apply(preview)
"""


def snapshot(root):
    return {str(p.relative_to(root)): p.read_bytes() if p.is_file() else None
            for p in root.rglob("*") if not p.name.endswith(".lock")}


class Migration(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.old = Path(tmp).resolve() / "Aida's old café"
        self.new = self.old.parent / "new"
        for root in (self.old, self.new):
            root.mkdir()
            (root / "config.yaml").write_bytes(b"model_name: old\n")
            (root / "seedling.py").write_bytes(b"raise AssertionError")
        for name in up.FOLDERS:
            (self.old / name).mkdir()
        (self.old / ".aida-profiles/family").mkdir()
        (self.old / "snapshots/empty").mkdir()
        self.history = self.old / "logs/history.jsonl"
        self.history.write_bytes(b"private")
        (self.old / "snapshots/notes").write_bytes(b"snapshot")
        (self.old / up.LOCAL).write_bytes(b"theme: light\n")
        self.source = snapshot(self.old)
        self.clean = snapshot(self.new)
        self.enterContext(patch.dict(os.environ, SEEDLING_DB_PATH=""))
        self.enterContext(redirect_stdout(io.StringIO()))

    def migrate(self):
        up.apply(up.plan(self.old, self.new))

    def check_retry(self):
        self.assertEqual(snapshot(self.old), self.source)
        self.assertEqual(snapshot(self.new), self.clean)
        self.migrate()
        self.assertEqual((self.new / "logs/history.jsonl").read_bytes(), b"private")
        self.assertTrue((self.new / ".aida-profiles/family").is_dir())
        self.assertTrue((self.new / "snapshots/empty").is_dir())
        self.assertEqual(bootstrap.effective(path=self.new / "config.yaml")["theme"], "light")
        self.assertEqual(snapshot(self.old), self.source)

    def crash(self, name):
        result = subprocess.run([sys.executable, "-B", "-c", CRASH, self.old, self.new, name],
                                cwd=Path(up.__file__).parent, timeout=30)
        self.assertEqual(result.returncode, 73)
        self.assertEqual((self.new / up.PENDING).is_dir(), name != "commit")

    def test_exit_after_commit_keeps_complete_installation(self):
        self.crash("commit")
        up.check_ready(self.new)
        for folder in up.FOLDERS:
            self.assertEqual(snapshot(self.old / folder), snapshot(self.new / folder))
        self.assertEqual(bootstrap.effective(path=self.new / "config.yaml")["theme"], "light")
        with self.assertRaisesRegex(ValueError, "fresh ZIP"):
            self.migrate()

    def test_destination_created_during_publish_is_preserved(self):
        rename = Path.rename

        def external_edit(path, dest):
            result = rename(path, dest)
            if dest == self.new / "logs":
                (self.new / up.LOCAL).write_bytes(b"theme: mine")
            return result

        with patch.object(Path, "rename", external_edit), self.assertRaisesRegex(ValueError, "destination changed"):
            self.migrate()
        self.assertEqual(snapshot(self.new), {**self.clean, up.LOCAL: b"theme: mine"})
        self.assertEqual(snapshot(self.old), self.source)

    def test_process_exit_after_each_move_and_retry_via_wizard(self):
        for index, name in enumerate([up.PENDING, *up.FOLDERS, up.LOCAL]):
            with self.subTest(after=name):
                self.new = self.old.parent / str(index)
                shutil.copytree(self.old.parent / "new", self.new)
                self.crash(name)
                with patch.object(bootstrap, "ROOT", self.new), patch("os.chdir"):
                    with self.assertRaisesRegex(ValueError, "unfinished"):
                        bootstrap.main(["web"])
                stopped = snapshot(self.new)
                with self.assertRaisesRegex(ValueError, "unfinished"):
                    up.run(self.new, self.old, dry_run=True)
                self.assertEqual(snapshot(self.new), stopped)
                with patch("builtins.input", return_value="yes"):
                    up.run(self.new, self.old)
                self.assertFalse((self.new / up.PENDING).exists())
                self.assertEqual(snapshot(self.old), self.source)
                for folder in up.FOLDERS:
                    self.assertEqual(snapshot(self.old / folder), snapshot(self.new / folder))
                self.assertEqual(bootstrap.effective(path=self.new / "config.yaml")["theme"], "light")

    def test_interrupt_before_each_move_then_retry(self):
        rename = Path.rename
        for index, name in enumerate([up.PENDING, *up.FOLDERS, up.LOCAL]):
            with self.subTest(before=name):
                self.new = self.old.parent / str(index)
                shutil.copytree(self.old.parent / "new", self.new)

                def interrupt(path, dest):
                    if dest == self.new / name:
                        raise KeyboardInterrupt
                    return rename(path, dest)

                with patch.object(Path, "rename", interrupt), self.assertRaises(KeyboardInterrupt):
                    self.migrate()
                self.check_retry()

    def test_rollback_interrupted_twice(self):
        rename = Path.rename

        def interrupt(path, dest):
            if dest == self.new / up.LOCAL or path == self.new / "logs":
                raise PermissionError("locked")
            return rename(path, dest)

        with patch.object(Path, "rename", interrupt):
            with self.assertRaisesRegex(ValueError, "unfinished"):
                self.migrate()
            with self.assertRaises(PermissionError):
                up.recover(self.new)
        up.recover(self.new)
        up.recover(self.new)
        self.assertEqual(snapshot(self.old), self.source)
        self.assertFalse(any((self.new / n).exists() for n in (*up.FOLDERS, up.LOCAL)))
        self.migrate()

    def test_recovery_refuses_changed_destination_before_moving_anything(self):
        self.crash(up.LOCAL)
        (self.new / "logs/history.jsonl").write_bytes(b"edited!")
        before = snapshot(self.new)
        with self.assertRaisesRegex(ValueError, "Cannot verify"):
            up.recover(self.new)
        self.assertEqual(snapshot(self.new), before)

    def test_broken_journal_and_outside_path(self):
        self.crash("logs")
        marker = self.new / up.PENDING / up.JOURNAL
        original = json.loads(marker.read_bytes())
        for contents in [b"{", b"[]", json.dumps(dict(original, **{"../new": []})).encode()]:
            marker.write_bytes(contents)
            with self.assertRaisesRegex(ValueError, "Cannot verify"):
                up.recover(self.new)
            self.assertTrue((self.new / "logs/history.jsonl").exists())
            self.assertEqual(snapshot(self.old), self.source)

    def test_busy_default_named_and_target(self):
        (self.old / "bootstrap.py").touch()
        for file in (self.old / ".seedling_db.lock", self.old / ".aida-profiles/family.lock",
                     self.new / ".seedling_db.lock"):
            with self.subTest(file=file), FileLock(str(file)), self.assertRaisesRegex(ValueError, "Close"):
                self.migrate()
        self.assertEqual(snapshot(self.new), self.clean)

    def test_disk_full_before_and_during_copy(self):
        with patch("shutil.disk_usage", return_value=SimpleNamespace(free=0)):
            with self.assertRaisesRegex(ValueError, "disk space"):
                self.migrate()

        def partial(src, dst):
            dst.write_bytes(b"part")
            raise OSError(errno.ENOSPC, "full")

        with patch("shutil.copyfile", partial), self.assertRaises(OSError):
            self.migrate()
        self.check_retry()

    def test_missing_permission_and_failed_flush(self):
        for operation in ("shutil.copyfile", "os.fsync"):
            with patch(operation, side_effect=PermissionError), self.assertRaises(PermissionError):
                self.migrate()
        self.check_retry()

    def test_silent_copy_corruption(self):
        with patch("shutil.copyfile", lambda src, dst: dst.write_bytes(b"corrupt")):
            with self.assertRaisesRegex(ValueError, "Verification"):
                self.migrate()
        self.check_retry()

    def test_inflight_source_changes_even_at_same_size_and_time(self):
        copy = shutil.copyfile

        def mutate(src, dst):
            copy(src, dst)
            if src == self.history:
                info = src.stat()
                src.write_bytes(b"changed")
                os.utime(src, ns=(info.st_atime_ns, info.st_mtime_ns))

        with patch("shutil.copyfile", mutate), self.assertRaisesRegex(ValueError, "changed"):
            self.migrate()
        self.assertEqual(self.history.read_bytes(), b"changed")
        self.assertEqual(snapshot(self.new), self.clean)

    def test_preview_invalidated_by_settings_change(self):
        preview = up.plan(self.old, self.new)
        (self.old / up.LOCAL).write_text("theme: dark")
        with self.assertRaisesRegex(ValueError, "changed"):
            up.apply(preview)
        self.assertEqual(snapshot(self.new), self.clean)

    def test_validation_timeout(self):
        (self.old / ".seedling_db/data").touch()
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("db", 120)) as run:
            with self.assertRaisesRegex(ValueError, "timed out"):
                self.migrate()
            self.assertEqual(run.call_args.kwargs["timeout"], 120)
        self.assertEqual(snapshot(self.new), self.clean)

    def test_lock_hard_link_cannot_truncate_other_files(self):
        (self.new / ".seedling_db.lock").hardlink_to(self.history)
        with self.assertRaisesRegex(ValueError, "hard link"):
            self.migrate()
        self.assertEqual(snapshot(self.old), self.source)

    def test_invalid_yaml_does_not_disclose_secrets(self):
        for raw in (b"openai_compat_api_key: [secret", b"\xff", b"- secret"):
            (self.old / up.LOCAL).write_bytes(raw)
            with self.assertRaises(ValueError) as error:
                self.migrate()
            self.assertNotIn("secret", str(error.exception))
            self.assertEqual(snapshot(self.new), self.clean)


class ModelFailures(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(tmp) / "config.yaml"
        self.base.write_bytes(b"model_name: a\nbase_model: b\ninference_backend: ollama\n")
        self.local = self.base.with_name(up.LOCAL)
        self.local.write_bytes(b"# preserve this comment\ntheme: aqua\n")
        self.before = snapshot(self.base.parent)
        self.app = local_ui.App(bootstrap.effective(path=self.base))
        self.session = self.app.session = Mock()
        self.enterContext(patch("bootstrap.installed", return_value=["a", "b", "c"]))
        save = bootstrap.save_models
        self.enterContext(patch("bootstrap.save_models",
                                lambda *a, **kw: save(*a, **kw, path=self.base)))

    def switch(self):
        self.app.call(dict(action="models", chat="c", review="b", confirmed=True))

    def unchanged(self):
        self.assertEqual(snapshot(self.base.parent), self.before)
        self.assertIs(self.app.session, self.session)
        self.assertEqual(self.app.cfg["model_name"], "a")

    def test_disk_failure_keeps_active_session_and_exact_settings(self):
        for operation in ("os.fsync", "os.replace"):
            with patch(operation, side_effect=OSError("full")), self.assertRaises(OSError):
                self.switch()
            self.session.end.assert_not_called()
            self.unchanged()

    def test_concurrent_edit_during_model_switch(self):
        write = up._write

        def edit(path, content):
            write(path, content)
            self.local.write_bytes(b"theme: mine")

        with patch.object(up, "_write", edit), self.assertRaisesRegex(ValueError, "Settings changed"):
            self.switch()
        self.assertEqual(self.local.read_bytes(), b"theme: mine")
        self.session.end.assert_not_called()

    def test_failed_session_end_restores_original_or_absent_override(self):
        self.session.end.side_effect = OSError("cannot save chat")
        for exists in (True, False):
            if not exists:
                self.local.unlink()
                self.before = snapshot(self.base.parent)
            with self.assertRaises(OSError):
                self.switch()
            self.unchanged()

    def test_failed_settings_rollback_leaves_recoverable_original(self):
        replace = os.replace

        def deny_restore(src, dst):
            if Path(src).name == "original":
                raise PermissionError
            return replace(src, dst)

        self.session.end.side_effect = OSError("cannot save chat")
        with patch("os.replace", deny_restore), self.assertRaisesRegex(ValueError, "Original settings"):
            self.switch()
        backup, = self.local.parent.glob(".aida-models-*/original")
        self.assertEqual(backup.read_bytes(), self.before[up.LOCAL])
        self.assertEqual(self.app.cfg["model_name"], "a")

    def test_second_probe_failure_and_unreachable_server(self):
        with patch("llm.create_backend_from_config") as create:
            create.return_value.chat.side_effect = [{"message": {"content": "Ready"}}, TimeoutError()]
            with self.assertRaisesRegex(ValueError, "unchanged"):
                self.app.call(dict(action="model-test", chat="c", review="b"))
        with patch("bootstrap.installed", side_effect=ConnectionError):
            with self.assertRaisesRegex(ValueError, "Cannot reach"):
                self.switch()
        self.session.end.assert_not_called()
        self.unchanged()

    def test_incomplete_and_precancelled_downloads(self):
        with patch("ollama.Client") as client:
            job = model_setup.Download("c")
            job.stop.set()
            job.run()
            client.assert_not_called()
            job = model_setup.Download("c")
            client.return_value.pull.return_value = []
            job.run()
            self.assertTrue(job.state["done"])
            self.assertIn("did not finish", job.state["error"])
        self.unchanged()


if __name__ == "__main__":
    unittest.main()
