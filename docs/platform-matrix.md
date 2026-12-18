# Gate 1: platform baseline

Unaccepted. Compare observations on v2.15.13 (a28388dbaa52aa52b353c3c37d81dfa9ec0b688a)
with offline measurements at the clean tooling commit. Neither Python imports nor
file-menu tests demonstrate a native Windows launcher or live inference.

| OS | Python | Evidence filename | Reviewed result |
| --- | --- | --- | --- |
| macOS | 3.12 | macOS-3.12.json | Indeterminate |
| Windows | 3.12 | Windows-3.12.json | Indeterminate |
| Ubuntu | 3.12 | Ubuntu-3.12.json | Indeterminate |
| Ubuntu | 3.11 | Ubuntu-3.11.json | Indeterminate |
| Ubuntu | 3.13 | Ubuntu-3.13.json | Indeterminate |

## Collect in disposable checkouts

Use a clean checkout per runner and fresh matching virtual environment. Set
GATE_SHELL to the invoking shell name. Run these from the repository root,
substituting the filename in the table. Keep evidence outside version control.

    python -m pip install -r requirements.txt
    python -m pip check
    python test_gate_baseline.py --negative-control
    python test_gate_baseline.py --focused --output evidence/macOS-3.12.json

Only the negative control must exit 1 with "persona_reload mismatch". Focused
requires seven passes: pip check, runtime imports, platform editor, synthetic
write, reload after process exit, removed module blocked, required skip blocked.
Review install logs and matrix job results, not just the uploaded JSON. Preserve
the raw artifacts; set reviewer from pending to a reviewer alias in reviewed
copies only. Never combine different candidate revisions.

## Reference inventory

On macOS 3.12 with rg available, run `python scripts/run_regressions.py`.
The generated evidence/offline.json enumerates IDs, exit codes and internal
[SKIP] reasons. At introduction: 130 tracked Python files compiled, 77 tracked
test*.py scripts (this gate uses --focused), schemas.py and eval.py, 79
offline entry points total. Count scripts separately from their internal skips.
test_live_deliberation.py uses mock inference. Only smoke_test.py is a separate
live scenario: run `python smoke_test.py --model MODEL` in a disposable checkout
with a named local model for any live claim. Without that evidence live status
is Indeterminate.

Each script runs against a fresh temporary copy of tracked files, with private
home, temporary paths, database, logs and snapshots. In disposable copies only,
test_filereader.py and test_rga_search.py redirect the author's absolute home
prefix to the temporary home; test_deliberation.py and test_live_deliberation.py
redirect shared /tmp/_ ledger prefixes under the temporary root. No personal
fixtures are copied. Optional gaps: mode-0 readability, absent soft-path and
stem samples, Windows literal star filenames, absent Desktop speed fixture and
the five rga-only search/scan cases listed in scripts/run_regressions.py.
Other skips or nonzero exits stop the run. Retain only redacted diagnostics.

## Human observations and decision

Collect three distinct new testers per OS without coaching. Record install,
first reply and first correction in order. Keep failures; blocked means a
prior failure prevented the attempt. Installation must be attempted; if a
participant withdraws before starting, recruit a replacement. After a failed
task, mark remaining tasks blocked. Record the reason in actual. Never
store transcripts, personal paths, secrets or real names. evidence/human.json
is an array of nine records, aliases T01 through T09, shaped like this example
(not an observation):

    {
      "sha": "a28388dbaa52aa52b353c3c37d81dfa9ec0b688a", "release": "v2.15.13",
      "os": "macOS", "arch": "", "shell": "", "backend": "", "model": "",
      "tester": "T01", "new_tester": true, "unassisted": true,
      "reviewer": "", "signed_off": false,
      "cases": [
        {"id":"install","expected":"pass","actual":"","status":"","skips":0},
        {"id":"first_reply","expected":"pass","actual":"","status":"","skips":0},
        {"id":"first_correction","expected":"pass","actual":"","status":"","skips":0}
      ]
    }

Use pass, fail or blocked (skips 1 only for blocked). If unavailable, describe
why no backend or model ran. Sign off only after reviewing the attempt.
Run `python test_gate_baseline.py` with all seven reviewed files in evidence/
or select another folder with --evidence. Exit 0 means matching complete records,
1 disagreement, 2 incomplete. The validator checks records, not human behavior.
Reviewer approval is separate and required before advancing.
