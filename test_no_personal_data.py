#!/usr/bin/env python3
"""The shipped files must describe no particular user or computer.

Run: ./.venv/bin/python test_no_personal_data.py
"""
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
PLACEHOLDER = {"you", "someone", "demo", "me", "name", "example", "user", "..."}
# Not a Windows path such as C:/Users/name, which temporary folders contain.
HOME = re.compile(r"(?<![:\w])/Users/([A-Za-z][\w.-]*)")


class NoPersonalData(unittest.TestCase):
    def test_shipped_config_searches_nothing_until_the_user_says_so(self):
        cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
        self.assertIs(cfg["rga_search_enabled"], False)
        self.assertEqual(cfg["rga_search_allowed_paths"], [])

    def test_built_in_prompt_names_no_user(self):
        self.assertNotRegex(guards.GUARD_TEXT, r"[Tt]he user is [A-Z]")
        self.assertIn("You are Aida, the user's AI presence", guards.GUARD_TEXT)

    def test_no_real_home_folder_in_shipped_text(self):
        for pattern in ("*.py", "*.md", "*.yaml", "*.sh", "*.command", "docs/**/*.md",
                        "docs/**/*.html", "scripts/**/*", "local_ui/*", "prompts/*"):
            for path in ROOT.glob(pattern):
                if (not path.is_file() or path.name.startswith("config.local")
                        or SKIP & set(path.relative_to(ROOT).parts)):
                    continue
                for name in HOME.findall(path.read_text(encoding="utf-8", errors="ignore")):
                    self.assertIn(name.lower(), PLACEHOLDER, path.name)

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
