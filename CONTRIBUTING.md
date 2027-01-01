# Contributing to Continuous-AI

Thanks for your interest. This is an experimental research runtime, so contributions of all sizes — bug reports, fixes, docs, and ideas — are welcome.

## Ground rules

- **Stay local-first.** The default path must work fully offline. Don't add required cloud dependencies; optional cloud features (like the Perplexity critic backend) must degrade gracefully when unavailable.
- **No stealth writes.** Any new state write should be logged, consistent with the runtime's auditability constraint.
- **Don't break schemas casually.** Changes to `schemas.py` affect stored state in LanceDB. Call them out explicitly in your PR.

New to the code? Start with the [code map](docs/code-map.md). If you add, rename or remove a file, update it: `test_code_map.py` checks.

## Development setup

```bash
git clone https://github.com/StewAlexander-com/continuous-ai.git
cd continuous-ai
bash setup.sh
```

Use **Python 3.11–3.13** (LanceDB's 3.14 wheels are still inconsistent across platforms). The core runs on macOS, Linux, and Windows; on Windows, run the shell scripts under WSL or Git Bash.

## Before opening a PR

Please keep CI green. The same checks run locally:

```bash
python -m compileall -q *.py     # everything compiles
python schemas.py                # dataclasses instantiate + serialize
python eval.py                   # storage + evaluation + failure-mode suite
python scripts/run_regressions.py  # every offline test (commit first: it tests tracked files)
python scripts/clean_install.py    # install the release archive as a new user (commit first)
```

The failure-mode suite needs `lancedb`, `pyarrow`, and `pyyaml` but not Ollama, so it runs in CI without a model server.

## Release gate: a clean install

Your computer is not a new user's computer. `scripts/clean_install.py` unpacks the same archive GitHub publishes as "Source code (zip)" into a temporary folder, gives it an empty home folder and no inherited settings, runs setup and a first conversation against a stand-in model server, and fails if your home folder, your checkout path or a private term reaches a prompt, the output or a saved file. No model runs, so it says nothing about answer quality.

A version tag publishes a release only after CI, including this gate, passes on the tagged commit.

To also check for names, addresses or hostnames that must never ship, put them one per line in `AIDA_PRIVATE_TERMS` (a repository secret in CI, or your own shell). Never commit that list. Failures name the file and the term's position, never the term. Leave out names that are meant to be public, such as the author credit in the license.

## Pull requests

- Keep changes focused; one concern per PR.
- Describe what changed and why.
- If you touched a runtime path, say how you verified it (e.g. a real `chat` session, `status`, `eval`).

## Reporting bugs

Open an issue with: what you ran, what happened, what you expected, your OS / Python / Ollama versions, and any relevant log lines from `logs/`.


## Optional corpus search (`rga`)

`:search` / `:scan` shell out to an installed [ripgrep-all](https://github.com/phiresky/ripgrep-all) binary (`rga`). It is **not vendored**. The binary is AGPL; this repo stays MIT and only invokes it as a subprocess (mere aggregation). `pandoc` / `poppler` are likewise system tools if those adapters run.

Install yourself if you want the flags on:

```bash
brew install ripgrep-all poppler pandoc   # macOS
# or your distro's ripgrep-all / pdftotext / pandoc packages
```

Leave `rga_search_enabled` and `security_scan_enabled` **false** unless you have also set `rga_search_allowed_paths`. The `:capabilities` command cannot turn flags on.

In chat: `:search <what>` — Aida interprets any English ask, searches, then reviews hits with a path:line contract. Optional specificity: token, `"quoted"`, `name <pat>`, `<what> /path/file.txt`, `in <dir> depth 1|3|all`. `rg` is the engine, not the product.

Capability tests:

```bash
python test_rga_capability_harness.py
```

## Writing release notes

For a tag such as `v2.18.1`, the release workflow uses `RELEASE_NOTES_2.18.1.md`. Follow [this example](RELEASE_NOTES_2.18.1.md).

1. Keep the release title comment on the first line. Name the change people will notice.
2. Before setup instructions, explain who benefits and what they can now do. For a fix, say whether existing users need to correct saved data or settings.
3. Give one way to check the change. For example, “Open Memory after correcting your name and check the saved entry.”
4. Include upgrade steps, optional settings, limits and test evidence where relevant. Distinguish an automated check from a measured improvement in replies.
5. Refresh the README release highlights and the website’s “What changed recently?” section when the release ships. Keep the links version-specific.

Editing a notes file on main leaves the published release unchanged. Update the GitHub release separately if its wording needs correction.
