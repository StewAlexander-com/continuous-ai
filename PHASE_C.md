# Phase C | Which memories would Aida select?

**Decision pending owner review.** This experiment starts from the accepted
[Phase B review service](https://github.com/StewAlexander-com/continuous-ai/pull/4).
It favors an accurate, revisable and independently inspectable understanding over
retrieving more records. A question can legitimately select nothing.

## Try it locally

Run `python review_phase_c.py` in the installed environment. The dedicated
sample profile opens in **Review**, separate from your ordinary memory and Phase B.
The top panel previews a question without sending it to the model. The controls
below it can deliberately edit the sample shadow records. Only use sample data.

| Question or action | Expected result |
| --- | --- |
| When are project updates due? | Every Monday, one preference. No checklist or pending reminder. |
| What is my reporting schedule? | Ask which scope. Choose Incident reports and try again for Friday. |
| When should I update my laptop? | No selection. A shared word is insufficient. |
| Compare the schedules for project updates and incident reports. | Both schedules, no hypothesis. |
| What are my preferences for project updates? | The owner's schedule, not a model hypothesis. |
| What was my project updates schedule last year? | Request a historical review time, not today's value. |
| Choose Fresh session or Off. | No ledger lookup by the selector and no selected records. |
| Correct the Monday schedule to Tuesday, then ask again. | Tuesday only. The checklist loses its support. Choose the earlier review event to see the old schedule labeled historical. |
| Withdraw Tuesday, then retry the earlier review time. | Neither version of the withdrawn preference returns. |

**Why these records?** explains exclusions. **Recheck receipt** recomputes the
selection against the same version and clock. **Save receipt JSON** omits question
and claim text but includes sensitive hashes, references, rule names and decisions.
Question hashes can be guessed. Protect exported files. Receipts are not saved
automatically, and reloading resets the question panel.

For an offline check run `python verify_selection.py /path/to/aida-selection.json`.
Enter the original question and scope if prompted. It uses the local sample ledger
read-only. To replay against a separately retained authorized snapshot, add
`--ledger /path/to/decisions.sqlite`. Match indicates reproducibility, not truth.
A changed ledger returns stale, an altered receipt or different question returns
mismatch, and unavailable source material can return indeterminate. The checksum
is not an external signature. No prior version is silently reactivated.

## What was tested

The independent tester locked 12 questions before the first run. The first run
matched 10 of 12 expected sets. It missed a current schedule expressed in the
past tense and an explicit two-scope comparison. All seven negative, ambiguous
and historical cases returned no records. After disclosure the same 12 questions
are regression tests, not a new blind benchmark. The exact questions and original
checksum are in `test_selection.py`. Run `python test_selection.py` locally.

The selector checks an entire validated shadow snapshot, never raw transcripts.
It uses ordered topic words, a small English alias list, exact record links and
a fixed result budget. It distinguishes owner preferences from hypotheses.
Ambiguous scopes abstain unless an explicit comparison is requested. Current
restrictions override historical eligibility. Review time means what had passed
review by that event, not an independently verified real-world effective date.
Use the explicit Off control for privacy; natural-language restrictions are heuristic.

Time and frequency only break topical ties with complete coverage. Tests use
32 UTC days and independent task families, cap daily occupancy at one and exclude
model echoes. The two-window score is twice the occupied days in the latest eight
days plus the preceding 24 days. Five Haar-style contrasts and occupied blocks are
diagnostics, not truth weights. The preview has no real task-activity log, so it
shows unknown rather than inventing activity from retrievals or reviews.

## What this does not establish

The selector does not inject or cite records in chat. Its mandatory constraints
are explicit preview rules, not learned preferences. It cannot establish general
paraphrase coverage: “progress bulletins” did not match “project updates.”
It has not demonstrated a multiscale advantage, improved answers, or production
readiness. Existing live retrieval is unchanged. Keep the next phase gated.
