# Memory identity and migration

## First principle for every phase

Do not build Aida around the objective of remembering as much as possible.
Build her around the objective of maintaining an increasingly accurate, revisable and independently inspectable understanding of the information entrusted to her.

Begin each phase by naming a concrete misunderstanding it prevents, how the owner can correct it, and what an independent reviewer can check. Compare against the simpler option, including retaining nothing. More records, more matches and more confident answers are not evidence of improvement.

Before advancing, demonstrate these outcomes with controlled examples:

- **Accuracy:** A frequent but obsolete claim loses to an applicable correction. Missing or conflicting evidence produces an explicit uncertainty or no use, not an invented fact.
- **Revision:** Correct one scoped claim without changing a neighboring claim. Verify the next relevant answer reflects the correction and that a withdrawn claim does not return.
- **Independent inspection:** A reviewer can trace the decision to permitted evidence, identify what changed and distinguish missing evidence from a verified result without trusting Aida’s explanation alone.
- **Restraint:** An unrelated question requires no memory. Reject added retention or complexity unless it improves a measured outcome without weakening the other safeguards.

Record Pass, Fail or Indeterminate for each applicable check. Infrastructure tests alone cannot establish answer quality. Keep unmet end-to-end gates open and production blocked.

## Phase A scope

Use a separate test profile. Before opening existing data, close other writers and
back up the entire profile. Reading an old state derives IDs in memory without
rewriting the state row. The next normal save persists the new fields. Older
builds may not understand them. Never downgrade in place or automatically
restore an old copy that might reactivate withdrawn information.

## Inspect a claim

Open Source & identity or run `python bootstrap.py memory provenance --json`.
To inspect one item, append its complete typed ID before `--json`, for example
`python bootstrap.py memory provenance fact:YOUR_ID --json`. Use the pair
(profile ID, typed record ID), not a list position. Inventory covers current
facts, active and archived beliefs and thread summaries retained in the current
state, not every historical database row or raw transcript.

When switching profiles, the storage connection follows the resolved database path.
A state carrying another profile's ID cannot replace a populated profile. Import
selected records into a new profile rather than copying a state into a live one.

An archived belief cannot return solely because its words overlap a new claim.
For example, “permitted” and “not permitted” must not support each other.
An exact re-derivation may revive a low-signal belief, but not a withdrawn source.
Active matching still uses lexical heuristics, not proof of semantic equivalence.

In terminal chat, `:forget-doc NAME` marks matching active and already archived
beliefs as withdrawn. The matching document tag cannot supply new beliefs while
the withdrawal marker is retained. A different source can earn its own record
without changing the withdrawn ID. The tag is derived from the attachment name,
not the file contents: renaming a file changes its tag, and reusing a name can
group different files. This is not erasure or a universal block on the claim.

An edit retains the ID, advances the revision and preserves origin. Reinforcement
updates last support without inventing a new wording. A live correction to an
existing duplicate retains the destination ID. The text digest is SHA-256 over
the current UTF-8 text, not proof of authorship, evidence integrity or truth.
Source times describe recorded events, not when a fact became true. Null means
unknown. A source reference may identify an operation rather than a transcript.

Legacy IDs derive from the saved session scope and original record fields when
no ID exists. Identical copies use occurrence order. Existing belief and thread
IDs survive. Legacy revision 1 is the migration baseline, not a historical count.
Treat legacy claims as unreviewed. Version 2 transfers preserve IDs in a new
profile; version 1 facts receive derived IDs. Imported attribution is not local
verification. Protect metadata exports: references and hashes can reveal information.

Phase A is not an admission gate, historical revision journal, or proof of review.
Existing recall policy remains in effect. If validation fails, stop writing and
inspect a copy rather than treating the profile as empty. Run
`python test_provenance.py` for isolated persistence and correction tests.
