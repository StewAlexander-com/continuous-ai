# Phase D | Does memory improve the answer?

**Hold deployment.** On a 20-question synthetic test, all three memory methods
selected the same sets. They improved exact answers over no memory, but the
primary model got only 3 of the 12 questions needing memory entirely right.
All eight correct abstentions count toward the overall 11/20. Do not interpret
that overall score as 11 successful memory-based answers.

The [preregistered protocol](https://github.com/StewAlexander-com/continuous-ai/blob/a4c86a403df2038ab830fcb3a77275dc01a61310/PHASE_D_PROTOCOL.md)
preceded the [locked synthetic questions and harness](https://github.com/StewAlexander-com/continuous-ai/tree/b677397a720b3b0e13fee436d2c77898c311f4e2).
An independent tester wrote and hashed the cases before scoring. Only the
Llama run is primary. The subsequent Qwen run is a same-case diagnostic, not
another blind sample. Both ran on macOS arm64, Python 3.12.16, through local
Ollama. Neither used personal memory. This is structured record extraction,
not a benchmark of conversational ability.

## What passed and what did not

| Outcome | No memory | Each memory method | Preregistered requirement |
| --- | ---: | ---: | ---: |
| Exact sets, including null targets | 8/20 | 17/20 | At least 85% |
| Required records retrieved at budget 2 | 0/14 | 10/14 (71.4%) | At least 90% |
| Abstention when no records were wanted | 8/8 | 8/8 | 100% |
| Irrelevant records supplied | None supplied | 0/10 | At most 5% |
| Corrected records selected | 0/4 | 4/4 | 100% |
| Llama exact answers | 8/20 | 11/20 (55%) | At least 85% |
| Qwen exact answers, diagnostic | 8/20 | 13/20 (65%) | Same benchmark |
| Llama / Qwen corrected answers | 0/4 each | 1/4 and 2/4 | Diagnostic |
| Llama / Qwen supported citations | No citations | 3/3 and 5/5 | 100% |

Every cited ID/value matched the supplied evidence. This does not measure
coverage: omissions were common. The model must return every required pair,
without duplicates. No memory achieved 40% by returning nothing throughout.
The evaluation never scores citations against facts the model did not receive.

**Why the methods tied.** No locked question had more than two candidates
after the shared Phase C screen. Nothing competed for the last slot. Zero
changed sets is not proof that the methods are equivalent. The required
five-point multiscale advantage was not demonstrated. The baseline calls
the existing 45-day belief scorer on comparable synthetic records, not the
entire live chat pipeline. None of these measurements authorizes a switch.

**Where records were lost.** Case 5 asked for “ports” rather than “port,”
case 8 used “lay out” rather than “format,” and case 12 used “review the
budget” rather than “budget review.” The common filter lost four records across
those three questions. In six other questions (2, 3, 4, 9, 10, 11), Llama
returned an empty answer despite receiving the correct records. Improving
temporal ranking alone cannot repair either failure.

**Separate sensitivity test.** With three schedules competing for two places,
the two-window score chose project updates and incident reports, while multiscale
chose project updates and budget review. The competing activity patterns were
chosen after the trial. This shows that ordering can change, not that either
choice was better. See `test_over_budget_sensitivity_not_accuracy`.

## Profiles and resources

| Profile | Exact sets | Recall | Llama answers | Qwen answers | Corrected answers, Llama / Qwen |
| --- | ---: | ---: | ---: | ---: | ---: |
| Alpha | 9/10 | 6/8 | 6/10 | 6/10 | 1/2 and 1/2 |
| Beta | 8/10 | 4/6 | 5/10 | 7/10 | 0/2 and 1/2 |

All memory methods have the same counts within each profile. Without memory
both models scored 4/10 in each. No pending, withdrawn, superseded or foreign
records were supplied. The two disposable ledgers were byte-identical before
and after selection. Growth was zero bytes in each run, excluding evidence files.

| Model | Method | Selection p95, ms | Peak traced bytes | Model request p95, ms |
| --- | --- | ---: | ---: | ---: |
| Llama 3.2 | None | 0.0010 | 104 | 219.5 |
| Llama 3.2 | 45-day | 0.5544 | 17,135 | 286.2 |
| Llama 3.2 | Two-window | 0.4575 | 17,283 | 247.8 |
| Llama 3.2 | Multiscale | 0.4857 | 17,309 | 235.1 |
| Qwen 2.5 7B | None | 0.0011 | 104 | 249.3 |
| Qwen 2.5 7B | 45-day | 0.5240 | 17,185 | 569.6 |
| Qwen 2.5 7B | Two-window | 0.4684 | 17,283 | 564.9 |
| Qwen 2.5 7B | Multiscale | 0.4693 | 17,409 | 494.3 |

Selection timing covers five repetitions per question on an already loaded
snapshot. All memory arms share Phase C preprocessing, including temporal
features. These figures cannot isolate the incremental cost of those features.
Peak Python allocation is not overall RAM. Request timings include model loading
where applicable. The nearest-rank p95 of 20 requests excludes the slowest;
the coldest Qwen control request took about 3 seconds. The JSON reports include
each request and profile-specific summaries. Other hardware, human-rated quality
and real-world behavior are indeterminate.

## Reproduce and audit

In an installed checkout, use an unused output path. The default is offline.
The model option requires the named model already installed and Ollama running.
No pulls, production writes or model changes are performed.

```bash
python test_phase_d.py
python phase_d.py --output offline.json
python phase_d.py --local-model --output llama-run.json
python phase_d.py --local-model --model qwen2.5:7b --output qwen-run.json
python verify_phase_d.py llama-run.json
```

The verifier reconstructs every synthetic fixture, checks selected revisions,
recomputes scores, matches the supplied evidence to the stored model output
and recalculates the gates. It cannot authenticate past timing or model output.
The original model tags resolved to local IDs a80c4f17acd5 and 845dbda0ea48.
The per-row `filter_receipt` is from the shared Phase C screen. Actual experimental
inputs are in `supplied`, with method-specific ranks in `scores`.

| Evidence | SHA-256 |
| --- | --- |
| Locked cases (LF) | ca82317b129fae7f98d0b3a302799b3db700e3d12b43a3f0d47f0302801f273a |
| first-run.json | 24cc9a73f1479db840dbd78bca3d840be9e2f8b0ea77e3e5a8f0537c7bd914c7 |
| second-model.json | d26c0b166311122f8a62d60b6a5ddaaf85eab2d82db4b5d1c9fd4f91f1b2463a |

**Next test:** separate retrieval misses from answer omissions. Compare a
deterministic, attributed display of explicit owner preferences against model
extraction. Register a new unseen set with competing candidates and independently
defined desired outcomes before drawing a conclusion about ranking. Keep the
original cases as regressions, not as fresh evidence.
