#!/usr/bin/env python3
"""Draw docs/assets/code-map/*.mmd as the pictures shown in docs/code-map.md.

The GitHub mobile app shows Mermaid as code, so the page uses PNG files. Edit a
.mmd file, then run:

    python scripts/gen_code_map.py

Needs Pillow and mermaid-cli (npm install -g @mermaid-js/mermaid-cli). Each
picture carries a fingerprint of its source, which test_code_map.py checks.
"""
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "docs" / "assets" / "code-map"
THEME = {
    "theme": "base",
    "themeVariables": {
        "fontFamily": "Arial, Helvetica, sans-serif", "fontSize": "18px",
        "primaryColor": "#e3f1f7", "primaryBorderColor": "#07577f", "primaryTextColor": "#101b25",
        "lineColor": "#3d5563", "clusterBkg": "#f5f8fa", "clusterBorder": "#9fb4bf",
        "edgeLabelBackground": "#ffffff", "titleColor": "#101b25",
    },
    "flowchart": {"wrappingWidth": 320, "nodeSpacing": 30, "rankSpacing": 44},
}


def fingerprint(source: Path) -> str:
    # Ignore line endings: Windows checkouts may convert them.
    text = source.read_text(encoding="utf-8").replace("\r\n", "\n")
    return "code-map:" + hashlib.sha256(text.encode()).hexdigest()


def main():
    from PIL import Image, ImageOps, PngImagePlugin
    with tempfile.TemporaryDirectory() as tmp:
        config = Path(tmp) / "theme.json"
        config.write_text(json.dumps(THEME), encoding="utf-8")
        for source in sorted(FOLDER.glob("*.mmd")):
            raw = Path(tmp) / "raw.png"
            subprocess.run(["mmdc", "-q", "-i", str(source), "-o", str(raw), "-c", str(config),
                            "-b", "white", "-s", "2"], check=True)
            # A solid background stays readable in light and dark themes.
            picture = ImageOps.expand(Image.open(raw).convert("RGB"), 32, "white").quantize(128)
            info = PngImagePlugin.PngInfo()
            info.add_text("source", fingerprint(source))
            picture.save(source.with_suffix(".png"), pnginfo=info)
            print(source.with_suffix(".png").name, picture.size)


if __name__ == "__main__":
    main()
