"""Exercise launcher upgrades in disposable directories, never the user's pins."""
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import bootstrap
from scripts import shortcuts
from scripts.macos import install


class Launchers(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.old = self.base / "Old Aida"
        self.new = self.base / "New Aida"
        for root in (self.old, self.new):
            root.mkdir()
            (root / "config.yaml").write_text("model_name: test\n")
            (root / "seedling.py").touch()
        self.enterContext(patch.dict(os.environ, SEEDLING_DB_PATH="", XDG_DATA_HOME=str(self.base)))

    def test_only_committed_upgrades_refresh(self):
        self.addCleanup(os.chdir, Path.cwd())
        options = ["setup", "--upgrade", str(self.old)]
        with patch.object(bootstrap, "ROOT", self.new), patch.object(shortcuts, "refresh") as refresh:
            bootstrap.main([*options, "--dry-run"])
            with patch("builtins.input", return_value="n"), self.assertRaises(ValueError):
                bootstrap.main(options)
            refresh.assert_not_called()
            with patch("builtins.input", return_value="y"):
                bootstrap.main(options)
            refresh.assert_called_once_with(self.old, self.new)

    def test_refresh_failure_does_not_fail_setup(self):
        with patch.object(sys, "platform", "linux"), patch.object(
                shortcuts, "linux_shortcut", side_effect=PermissionError("read-only")):
            with patch("sys.stderr") as err:
                shortcuts.refresh(self.old, self.new)
                err.write.assert_called()

    def test_mac_matches_only_the_relevant_installation(self):
        app = self.base / "Aida.app"
        info = app / "Contents/Info.plist"
        info.parent.mkdir(parents=True)
        with patch.object(install, "install") as replace:
            for bundle, root in [("unrelated", self.old), (install.BUNDLE_ID, self.new)]:
                info.write_bytes(plistlib.dumps(dict(CFBundleIdentifier=bundle, AidaRoot=str(root))))
                install.refresh_existing(app, self.old, self.new)
            replace.assert_not_called()
            info.write_bytes(plistlib.dumps(dict(CFBundleIdentifier=install.BUNDLE_ID,
                                               AidaRoot=str(self.old), CFBundleVersion="3")))
            install.refresh_existing(app, self.old, self.new)
            replace.assert_called_once_with(app, self.new)

    @unittest.skipUnless(os.name == "posix", "Desktop entry paths")
    def test_linux_launcher_is_opt_in_and_preserves_edits(self):
        path = self.base / "applications/ai.honest-aida.Aida.desktop"
        shortcuts.linux_shortcut(self.old, self.new)
        self.assertFalse(path.exists())
        shortcuts.linux_shortcut(self.old, self.old, create=True)
        shortcuts.linux_shortcut(self.old, self.new)
        data = path.read_text()
        self.assertIn(f'Exec=bash "{self.new}/run.sh"', data)
        self.assertIn(f'Icon={self.new}/docs/assets/aida-ribbon.png', data)
        self.assertNotIn(str(self.old), data)
        path.write_text("custom")
        shortcuts.linux_shortcut(self.new, self.old)
        self.assertEqual(path.read_text(), "custom")
        with self.assertRaises(ValueError):
            shortcuts.linux_shortcut(self.new, self.new, create=True)

    @unittest.skipUnless(sys.platform == "win32", "Windows Shell links")
    def test_windows_shell_links(self):
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                        str(bootstrap.ROOT / "scripts/test-windows-shortcut.ps1"),
                        str(self.old), str(self.new)], check=True, timeout=45)


if __name__ == "__main__":
    unittest.main()
