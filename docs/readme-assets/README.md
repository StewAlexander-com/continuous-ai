# README visual sources

- `hero*.jpg` uses the website’s [ribbon renderer](../assets/ribbon-hero.js) in reduced-motion mode with separate desktop and phone layouts.
- `chat*.png` and `memory*.png` capture the [local web interface](../../local_ui/) at commit `9e62e4b` in Chromium at 860 and 390 CSS pixels wide. Both use the desktop launcher’s web UI at different widths. The narrower capture illustrates responsive layout. It does not show the paired iPhone client.
- The screenshot session used scripted API responses for a fictional conversation and a sample preference. No personal records, live model output or model evaluation results appear in the screenshots. To refresh them, use a clean test profile or mock responses, show the change from one example to two and verify the Memory controls are visible.
- `memory-story*.svg` illustrates how to inspect and correct a preference and question a conclusion.
- `local-flow*.svg` shows default local operation and the optional Perplexity review path. Check changes against `config.yaml`, `llm.py` and `critic.py`.
- `url-probe*.png` separates the [historical model results](../../RELEASE_NOTES_2.15.9.md) from the subsequent [automated URL check](../../test_offline_url_gate.py). See the [data](url-probe.csv) and [test scope](../readme-evidence.md). Rebuilding the figures does not rerun either test.

To regenerate the charts with Matplotlib installed, run

```bash
python docs/readme-assets/generate-evidence.py
```
