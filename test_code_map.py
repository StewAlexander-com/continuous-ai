#!/usr/bin/env python3
"""docs/code-map.md must list every app file, and only files that exist.

Run: ./.venv/bin/python test_code_map.py
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAP = (ROOT / "docs" / "code-map.md").read_text(encoding="utf-8")
NAMED = set(re.findall(r"`([^`\s]+)`", MAP))


class CodeMap(unittest.TestCase):
    def test_every_python_file_is_on_the_map(self):
        files = {p.name for p in ROOT.glob("*.py") if not p.name.startswith("test_")}
        self.assertEqual(sorted(files - NAMED), [], "add these to docs/code-map.md")

    def test_every_named_file_exists(self):
        named = {n for n in NAMED if re.search(r"\.(py|js|yaml|sh|cmd|command)$", n) and "*" not in n}
        # Your own settings file is created on first use, not shipped.
        missing = {n for n in named - {"config.local.yaml"} if not (ROOT / n).is_file()}
        self.assertEqual(sorted(missing), [])

    def test_links_and_anchors_resolve(self):
        heads = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-")
                 for h in re.findall(r"^#+ (.+)$", re.sub(r"```.*?```", "", MAP, flags=re.S), re.M)}
        for target in re.findall(r"\]\(([^)]+)\)", MAP):
            if target.startswith("#"):
                self.assertIn(target[1:], heads)
            elif not target.startswith("http"):
                self.assertTrue((ROOT / "docs" / target.split("#")[0]).exists(), target)

    def test_pictures_show_everywhere_and_match_their_source(self):
        # The GitHub mobile app shows Mermaid blocks as code.
        self.assertNotIn("```mermaid", MAP)
        from scripts.gen_code_map import FOLDER, fingerprint
        sources = {p.stem for p in FOLDER.glob("*.mmd")}
        self.assertEqual(sources, set(re.findall(r'src="assets/code-map/(\w+)\.png"', MAP)))
        for name in sources:
            picture = (FOLDER / f"{name}.png").read_bytes()
            self.assertIn(fingerprint(FOLDER / f"{name}.mmd").encode(), picture,
                          f"{name}.mmd changed. Run: python scripts/gen_code_map.py")


if __name__ == "__main__":
    unittest.main()
