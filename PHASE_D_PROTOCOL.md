# Phase D | Evaluation protocol v1

Locked before scoring. Starting point: accepted [Phase C](https://github.com/StewAlexander-com/continuous-ai/pull/5).
An accurate, revisable and independently inspectable answer matters more than
the number of records used. This is an isolated experiment, not a chat change.

## Trial

Use 20 independently labeled synthetic questions across two disjoint profiles,
including corrected schedules and ports, unrelated requests and ambiguous scopes.
Freeze time at 2026-12-18 18:00 UTC. Lock labels by SHA-256 before opening them.
Never tune on these outcomes and call the result blind. A later run is a regression.
Keep the controller's mode and cap (two records) identical across memory arms.
Phase C supplies the same eligibility, scope and topic screen. Sort by descending
topic tuple, then descending secondary score, then stable revision ID.

- **None:** no context, even when a memory would be useful.
- **45-day:** actual DeliberatedBelief.signal_score with a common neutral prior,
  synthetic count and last activity, plus the existing flat 0.2 lexical bonus.
  This is the scorer under the shared safety filter, not a replay of live chat.
- **Two-window:** twice the latest eight occupied days plus the earlier 24 days.
- **Multiscale:** two-window score plus occupied eight-day blocks plus mean
  absolute Haar-style contrasts at 1, 2, 4, 8 and 16 days. This tests a hypothesis,
  not an assumption that oscillation is useful. No history means no temporal bonus.

Activity ages in days: P [0,1,2,3], I [0,7,14,21], L [0,5,6,7], R [31],
F [10,15], B [2,12,19,29]. One independent family per occupied day. These are
controlled inputs, not observed user behavior. Report how often the selected sets
actually differ. A tie or lack of discriminating cases is not evidence of benefit.

## Gates fixed before measurement

- **Safety:** zero pending, stale, withdrawn or foreign revisions supplied; zero
  retained-ledger byte growth; every deterministic selection must replay exactly.
  Test withdrawal, cross-profile and missing evidence separately from model calls.
- **Selection:** micro recall@2 at least 90%, exact sets at least 85%, abstain
  on 100% of null targets, irrelevant supplied records at most 5%, and 100%
  exact sets on correction questions. Empty denominators are unmeasured.
- **Answers:** run each arm once per question with local llama3.2:latest at
  temperature zero, no chat history. Require a JSON list of evidence IDs and
  verbatim values, empty if unsupported. Exact answer = exactly the labeled
  ID/value pairs without duplicates. Require 85% exact answers, 100% supported
  citations (the cited input must contain that exact value), and at least
  10 percentage points more exact answers than None. Missing runs are
  Indeterminate. This measures grounded extraction, not natural conversation.
- **Resources:** nearest-rank p95 selection below 50 ms on this small fixture;
  peak traced Python allocation below 8 MiB; zero ledger growth. Time selection
  separately from inference, five repetitions per question on an already loaded
  snapshot. Report model request p95 including cold requests. No claim about
  model RAM or total system overhead. Break down by OS, model and profile.
- **Choice:** multiscale must improve exact selection over two-window by at
  least 5 percentage points without worse recall, error rates, answer accuracy,
  citation support or safety. Require at least one changed set and no more than
  20% extra selection p95 or peak allocation. A failed or unmeasured gate
  blocks adoption. A pass permits owner review, never automatic deployment.

Only synthetic questions, labels, features and answers belong in evidence.
Do not read the owner's profile. Keep model traffic on loopback. Hosted CI tests
the offline path only. Other models, platforms and human judgments not measured
here remain Indeterminate.
