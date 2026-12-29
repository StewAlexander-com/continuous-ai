"""Render historical results separately from the later URL check."""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

OUT = Path(__file__).resolve().parent
with (OUT / "url-probe.csv").open(encoding="utf-8") as data:
    rows = list(csv.DictReader(data))

# The separate software check is documented in ../readme-evidence.md.
for mobile in (False, True):
    width, height = (420, 575) if mobile else (1000, 392)
    fig = plt.figure(figsize=(width / 72, height / 72), dpi=144, facecolor="#10152c")
    white, gold, muted = "#fff9f1", "#ffda98", "#cad5ea"

    def label(x, y, text, size=19, color=white, **options):
        fig.text(x / width, 1 - y / height, text, fontsize=size, color=color,
                 va="center", **options)

    def box(x, y, w, h, color):
        fig.add_artist(Rectangle((x / width, 1 - (y + h) / height), w / width,
                                 h / height, color=color, linewidth=0))

    x = 22 if mobile else 34
    label(x, 33, "EARLIER TEST   /   LLAMA 3.2", 15, gold, weight="bold")
    label(x, 77, "Could Aida read the link?", 26 if mobile else 32, family="serif")
    label(x, 117, "No. How often did the model say so?", 19, muted)
    for i, row in enumerate(rows):
        y = 164 + i * 64
        hits, total = int(row["correct_refusals"]), int(row["attempts"])
        label(x, y, row["url_type"], 19)
        right = width - x if mobile else 552
        label(right, y, f"{hits} / {total}", 19, gold, ha="right", weight="bold")
        box(x, y + 18, right - x, 8, "#303c55")
        box(x, y + 18, (right - x) * hits / total, 8, gold)
    label(x, 349, "Prompt instructions alone · One machine", 16, muted)

    left, top = (0, 378) if mobile else (590, 0)
    box(left, top, width - left, height - top, "#192440")
    x = left + (22 if mobile else 32)
    label(x, top + 32, "LATER TEST   /   SOFTWARE CHECK", 15, gold, weight="bold")
    label(x, top + (76 if mobile else 106), "24 of 24 passed", 30 if mobile else 37, family="serif")
    lines = (["Aida blocked all 24 tested requests", "before they reached the model.",
              "This measures only the URL check."] if mobile else
             ["Aida blocked all 24 tested requests", "to read a link before they reached",
              "the model.", "", "This tests the URL check alone.", "Overall accuracy is still unknown."])
    for j, line in enumerate(lines):
        label(x, top + (117 if mobile else 171) + j * (26 if mobile else 32), line, 18 if mobile else 19, muted)
    fig.savefig(OUT / ("url-probe-mobile.png" if mobile else "url-probe.png"))
    plt.close(fig)
