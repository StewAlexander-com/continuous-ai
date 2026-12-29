#!/usr/bin/env python3
"""The shipped files must describe no particular user or computer.

Run: ./.venv/bin/python test_no_personal_data.py
"""
import os
import re
import tempfile
import unittest
from pathlib import Path

import yaml

import guards
import upgrade

ROOT = Path(__file__).resolve().parent
SKIP = {".git", ".venv", ".worktrees", "node_modules", "__pycache__", "logs", ".seedling_db",
        ".aida-profiles", "snapshots", "plans", "plugins", "adapters", "training_data"}
PLACEHOLDER = {"you", "someone", "demo", "me", "name", "example", "user", "sam", "..."}
# A home folder on macOS, Linux or Windows. The first form skips C:/Users/name,
# which temporary folders contain; the last one covers it deliberately.
HOME = re.compile(r"(?<![:\w])/(?:Users|home)/([A-Za-z][\w.-]*)"
                  r"|[A-Za-z]:[\\/]+Users[\\/]+([A-Za-z][\w.-]*)")
BINARY = {".png", ".jpg", ".jpeg", ".webp", ".ico", ".icns", ".gif", ".onnx", ".bin", ".pdf", ".zip"}


def _disposable_root():
    """scripts/run_regressions.py copies the project to <temp>/src, points the
    temp folder at <temp>/home and rewrites a few fixtures to paths under <temp>.
    On Windows <temp> sits inside the runner's home, so only in such a copy is
    that one folder not a finding. A normal checkout returns nothing."""
    temp = Path(tempfile.gettempdir())
    if ROOT.name == "src" and temp.resolve().parent == ROOT.parent:
        # Windows may spell the same folder in long and short (8.3) form.
        return {ROOT.parent.as_posix(), temp.parent.as_posix()}
    return set()


def shipped_text():
    """Every text file a release would carry, wherever it sits in the project."""
    own = _disposable_root()
    for path in sorted(ROOT.rglob("*")):
        parts = path.relative_to(ROOT).parts
        if (path.is_file() and not SKIP & set(parts) and path.suffix.lower() not in BINARY
                and not path.name.startswith("config.local")):
            text = path.read_text(encoding="utf-8", errors="ignore")
            for folder in own:
                text = text.replace(folder, "<disposable>")
            yield path, text


class NoPersonalData(unittest.TestCase):
    def test_shipped_config_searches_nothing_until_the_user_says_so(self):
        cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
        self.assertIs(cfg["rga_search_enabled"], False)
        self.assertEqual(cfg["rga_search_allowed_paths"], [])

    def test_built_in_prompt_names_no_user(self):
        self.assertNotRegex(guards.GUARD_TEXT, r"[Tt]he user is [A-Z]")
        self.assertIn("You are Aida, the user's AI presence", guards.GUARD_TEXT)

    def test_no_real_home_folder_in_shipped_text(self):
        for path, text in shipped_text():
            for match in HOME.finditer(text):
                name = match.group(1) or match.group(2)
                self.assertIn(name.lower(), PLACEHOLDER, path.name)

    def test_home_pattern_covers_macos_linux_and_windows(self):
        # Built from a template so this file holds no home folder of its own.
        for template in ("/Users/{}/x", "/home/{}/x", "C:\\Users\\{}\\x", "C:/Users/{}/x",
                         "C:\\\\Users\\\\{}"):
            sample = template.format("realname")
            found = [m.group(1) or m.group(2) for m in HOME.finditer(sample)]
            self.assertEqual(found, ["realname"], sample)

    def test_no_private_term_in_shipped_text(self):
        """AIDA_PRIVATE_TERMS holds one term per line and stays out of the project
        (a CI secret, or your own shell). A failure names the file and the term's
        position in the list, never the term."""
        terms = [t.strip() for t in re.split(r"[\r\n]+", os.environ.get("AIDA_PRIVATE_TERMS", ""))
                 if len(t.strip()) >= 3]
        if not terms:
            self.skipTest("AIDA_PRIVATE_TERMS is not set")
        for path, text in shipped_text():
            for index, term in enumerate(terms, 1):
                if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text, re.I):
                    self.fail(f"private term #{index} appears in {path.relative_to(ROOT)}")

    def test_upgrade_drops_search_folders_from_another_computer(self):
        with tempfile.TemporaryDirectory() as mine:
            gone = str(Path(mine) / "not-here")
            settings = {"rga_search_enabled": True, "rga_search_allowed_paths": [gone, mine]}
            upgrade._search_folders(settings)
            self.assertEqual(settings, {"rga_search_enabled": True, "rga_search_allowed_paths": [mine]})
            settings = {"rga_search_enabled": True, "rga_search_allowed_paths": [gone]}
            upgrade._search_folders(settings)
            self.assertEqual(settings, {"rga_search_enabled": False, "rga_search_allowed_paths": []})


if __name__ == "__main__":
    unittest.main()
