# Phase B | Shadow memory review

Start from accuracy, revision and independent inspection, not retention. A quoted
preference is not the owner's instruction. A template derived from an old schedule
should not quietly survive a correction to that schedule.

**Phase A baseline:** The owner accepted [PR #3](https://github.com/StewAlexander-com/continuous-ai/pull/3)
on 18 December 2026. This development branch starts from the merged tree.
**Phase B status:** opt-in shadow evaluation only. No change to what chat uses.

## Try the local preview

From this checkout, run `python review_phase_b.py` in the installed environment.
It uses a separate sample database and opens Review. The example rows are simulated,
not records of the owner's actual preferences. Chat is optional and uses an installed
llama3.2 model; review decisions run without a model. Repeating the command reopens
the same workspace. Closing the tab does not reset it.

1. **Check the baseline.** Expect three eligible examples, one pending reminder
   and none on hold. Under unreviewed sources, the document quotation remains
   pending. Its source tag does not grant user authority.
2. **Test disagreement.** Under Try a new preference, enter scope `Project updates`,
   property `Schedule`, value `Every other Monday`. Both schedules should be disputed.
   The Monday checklist and pending reminder should be suspended. Incident reports
   on Friday should remain eligible. Expected count: one eligible, four on hold.
3. **Resolve it.** Choose the every-other-Monday value. Only that schedule and
   the unrelated Friday schedule should be eligible. The dependent conclusions
   stay suspended, not silently revived. Open Evidence & decision to see the
   revision, predecessor, reviewer, reason, alternative and reopening condition.
4. **Try a correction.** Correct the surviving project schedule to Tuesday. Verify
   the same ID, next revision, prior version superseded, Friday unchanged. Reopen
   the launcher to check persistence. Withdraw the new schedule if desired.
5. **Challenge a conclusion.** Propose a conclusion from the Friday preference.
   It starts pending. Try “No objection found.” as the alternative. It should
   remain pending. A meaningful reason, alternative and reopening condition are
   required for the owner to approve a hypothesis. The form checks structure,
   not semantic truth. A proposal cannot override a preference in the same slot.
6. **Inspect receipts.** Save decision receipts and run
   `python verify_shadow.py /path/to/aida-shadow-receipts.json`. Compare the final
   checksum with a separately saved copy. Changing an event without updating the
   chain must fail verification. A complete rewrite or truncation with a revised
   count is not independently detectable without an external checkpoint.

## What this tests

- The web API offers distinct operations for explicit, scoped self-reports,
  hypotheses, reviews, corrections, conflict resolution and withdrawals. Clients
  cannot submit an eligibility verdict. Revocation needs no reviewer or model.
- The Phase A inventory is compared on demand, not intercepted during chat.
  Current fact, belief, archive, thread, style and prior metadata are observed
  without copying claim text or reading raw transcripts. Imported, legacy and
  model sources cannot grant themselves approval. No review decisions are
  projected back to Phase A. A shadow withdrawal does **not** remove a live fact.
- A SQLite transaction records each decision and its consequences. Stale versions
  and mismatched profiles are rejected. Evidence groups name exact versions:
  every member of one group must stand, and another complete group can independently
  support a conclusion. Cycles alone provide no support. The browser creates
  single-parent examples; the service tests cover groups and chains.
- SQLite stores the shadow entries and human review text locally in plain text
  in `.aida-test-db-phase-b-demo.shadow/decisions.sqlite`. Withdrawals retain
  history. Use synthetic data only. Receipts omit entered text but still contain
  identifiers, hashes, source labels and reasons. Local checksums are not signatures.

## Acceptance boundary

Run `python test_admission.py` for the targeted tests. A passing run is not
permission to enable review for actual answers. This preview tests current scoped
decisions, not arbitrary natural-language equivalence, backdated effective intervals,
automatic model adjudication, true erasure, or external tamper proof. Unreviewed
sources remain outside the shadow eligible set. The existing live retrieval path
has not been converted to enforce this policy.
