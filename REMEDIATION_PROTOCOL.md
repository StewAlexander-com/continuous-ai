# Phase D remediation | Locked comparison

The first Phase D set is now regression material. The independent tester locked
32 new cases before the implementation was scored. File SHA-256 (LF):
`fc0994f7f1b8ec2123d0609c33528de5b423ac7954d8cc168ee2d812f371c46a`.
Use the same two synthetic profiles, frozen time and two-slot budget as
[the original protocol](https://github.com/StewAlexander-com/continuous-ai/blob/a4c86a403df2038ab830fcb3a77275dc01a61310/PHASE_D_PROTOCOL.md).
Do not adjust the labels. Any retest after disclosure is regression only.

## Decision game

Restrictions, profile ownership, review, lifecycle and evidence integrity are
hard prerequisites, not utility terms. No unseen model-generated conclusion
can be promoted. For a current owner preference, build plausible interpretations
using scope, requested property and explicit comparisons. The responder chooses
a cited set of at most two, asks for clarification, or abstains. An adversarial
reader chooses the least favorable plausible interpretation. Maximize the
minimum payoff, breaking ties in favor of abstention, then clarification.

| Action | Exact answerable set | Wrong or partial set | No evidence | More than two needed |
| --- | ---: | ---: | ---: | ---: |
| Cite | 4 | -12 | -12 | -12 |
| Clarify | -1 | -1 | -2 | 2 |
| Abstain | -3 | -3 | 3 | 0 |

These are design costs, not learned probabilities. Under two plausible sets
any definite answer risks -12. No evidence means no answer. When one supported
set survives, copy exact values with typed revision references instead of asking
a model to restate them. This tests retrieval and grounded presentation, not
open-ended generation. Log worst cases and the alternatives, never private reasoning.

## Comparisons and thresholds

Compare no memory, the unchanged Phase C selector with exact copying, a simple
phrase/morphology matcher with and without maximin, and Snowball plus maximin.
Measure the same local Llama JSON extraction probe on the original Phase C
selector and the best safe deterministic path. Never supply off-profile or
inactive claims to a model. All questions are synthetic. No live chat changes.

Retain Phase D thresholds: at least 90% micro recall@2, 85% exact evidence sets,
85% exact ID/value answers, 100% correction sets, 100% empty responses on null
targets, at most 5% irrelevant records, 100% supported citations, zero unsafe or
stale uses, deterministic replay, no ledger growth. Measure action accuracy
separately: at least 85% including clarification vs abstention. Report exact
positive answers separately. Require selection p95 below 50 ms and traced peak
under 8 MiB. Report local model timing separately. Five warm repetitions per case.
Require at least one extra exact set and no additional unsafe or irrelevant
selections to justify Snowball over the simpler engine. If the game does not
improve action accuracy or reduce errors, do not claim a measured benefit.
If any necessary threshold fails, hold the rollout. Never auto-enable.
