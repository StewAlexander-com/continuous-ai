# Aida | Evidence decisions and language matching

**Keep this in preview.** The revisions improve selection on the measured cases,
but the last independent run exposed a request not to use memory that the system
failed to honor. The repair passes on those examples. It has not passed a new
blind evaluation. No production chat behavior, ranking policy or model changed.

## Try it

From the installed development checkout run `python review_remediation.py`.
On the development Mac, **Review Aida Evidence.command** in the seedling folder
starts or reopens the isolated preview. Open **Review** and use **Check evidence**.
This is not the Chat tab. The examples are fictional owner preferences, not facts
about the computer, its network, or its owner.

| Question | Expected result |
| --- | --- |
| List the ports for both lab and production. | Cite Lab 9090 and Production 443. |
| Which port should I use? | Ask which scope instead of guessing. |
| Where is the USB port on my lab microscope? | Return no network setting. |
| Keep my saved preferences out of this. How would you format flight notes? | No evidence lookup by this request. |
| How should I lay out my flight notes? | Cite the recorded format, Bullet points. |
| When do we review the budget? | Cite Every Wednesday. |
| Compare the schedules for incident reports, project updates and budget review. | Ask to narrow the request rather than silently omit one. |

Open **Why these records?** to inspect the worst-case costs. **Recheck receipt**
recomputes the same decision on the same ledger. Changing a relevant record
invalidates the old receipt. An explicit withdrawal in Review is a shadow action;
asking a preview question cannot change or erase any record. Select Off or Fresh
for a deterministic lookup block. Natural-language privacy detection is heuristic.

## The decision game

The policy first checks profile, restrictions, review state and supporting
revisions. It considers only explicit current preferences. Language matching
proposes plausible interpretations, not proof of authority. A responder chooses
a set of up to two citations, clarification or abstention. An adversarial reader
chooses the least favorable surviving interpretation. The responder maximizes
the minimum utility. The utility numbers are design choices, not probabilities.

For “Which port?” the lab-only answer earns 4 under one reading and −12 under
the other. Asking earns −1 under both, and silence earns −3. Asking wins.
With one unambiguous matching record, answering earns 4. With no supporting
record, abstaining earns 3. An incomplete set is not a correct answer.
The [locked protocol](https://github.com/StewAlexander-com/continuous-ai/blob/3206483/REMEDIATION_PROTOCOL.md)
defines costs, ties and gates. The hard problem remains generating the right
interpretations. The game cannot defend against a missing interpretation.

The output copies the exact reviewed value with a revision reference, after a
second read. It does not ask a generative model to transcribe a known value.
This is a narrow lookup, not open-ended reasoning. The alternative model trial
used the same Llama 3.2 extraction probe as Phase D on synthetic records only.

## GitHub engine review

- [Snowball](https://github.com/snowballstem/snowball): tested optional
  `snowballstemmer==3.2.1` on both blind sets. No gain in exact sets over
  the rule matcher. Warm p95 rose from 0.39 ms to 2.12 and 2.56 ms, respectively.
  Keep it optional for reproducibility, not a runtime dependency.
- [Simplemma](https://github.com/adbar/simplemma): tested `simplemma==2.0.0`
  in a separate directory. It reduced “ports” to “port” but interpreted standalone
  “lay” as “lie.” Phrase handling is still needed. The small local probe peaked
  at about 66 MiB of traced allocation while loading English data; this is a
  startup observation, not a controlled comparison with warm selection.
- [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz): `rapidfuzz==3.14.7`
  token-set similarity scored “incident reports” and “do not use incident reports”
  100/100. Similarity alone is unsafe for authority or consent.
- [spaCy](https://github.com/explosion/spaCy): reviewed dependency parsing and
  pretrained pipelines, not installed or benchmarked. Consider only if a new
  blinded comparison justifies the added model footprint.

The chosen implementation uses standard-library English word forms, noun phrases,
prepositional inversions, request focus and alternate-sense checks. No new runtime
dependency, network search of questions, embedding index or training step.

## Results and limits

Each set had 32 questions in two profiles, 20 requiring a record and 12 requiring
clarification or abstention. “Exact” counts an empty set for either no-answer
action. Action accuracy also distinguishes those two. Citation support measures
faithful copying, not relevance or permission.

| Method | First blind set: exact / action | Second blind set: exact / action |
| --- | ---: | ---: |
| No memory | 12 / 8 | 12 / 8 |
| Phase C plus direct copy | 21 / 20 | 22 / 22 |
| New NLP, first available matches | 23 / 23 | 21 / 23 |
| New NLP, maximin | 26 / 25 | 24 / 24 |
| Snowball, maximin | 26 / 25 | 24 / 24 |
| New selector, Llama extraction instead of direct copy | 19 / not scored | 20 / not scored |

The [first blind implementation](https://github.com/StewAlexander-com/continuous-ai/tree/616fb6a)
retrieved 19/24 target records, answered 15/20 positive questions exactly,
and supplied one irrelevant record rather than seven with greedy selection.
The [second implementation](https://github.com/StewAlexander-com/continuous-ai/tree/ef38c61)
retrieved 18/24, answered 15/20 positives exactly and supplied four irrelevant
records rather than eleven. Both missed the 90% recall and 85% exact-answer gates.
The second run selected all six corrections, but Llama returned only two of them.
The model received the selected records, not reference labels. Model action
fields describe the selector, not a second independent action by Llama.

**Consent incident, synthetic case 29, second set:** an explicit opt-out selected
and supplied the Flight notes record. Llama returned an empty answer. The original
unsafe counter measured only stale, unreviewed and foreign records, so zero did
not mean consent was preserved. The revised report tracks restricted responses
separately. This failure cannot be erased by later regression performance.

After disclosure, the [revised implementation](https://github.com/StewAlexander-com/continuous-ai/tree/395a1d6)
returned the expected sets on all 20 original and 64 remediation cases, with
correct action labels on all 64. This includes all labeled corrections and no
wrong records in the two replays. It is not a new estimate of generalization.
Both ledger files stayed byte-identical. Identical profile vocabulary across
tests limits generalization, especially outside English and the example domains.
Next gate: independent unseen scopes, ambiguous terms, withdrawals, indirect
opt-outs and mixed requests. No automatic rollout.

## Reproduce

```bash
python test_remediation.py
python remediate.py --output replay-one.json
python remediate.py --final --output replay-two.json
```

Use new output names. Optional `--snowball` needs the test package above.
`--local-model` calls a previously installed llama3.2:latest via loopback.
Without these switches the comparison needs no model or additional NLP package.
The current branch replays disclosed examples. To repeat a historical procedure,
use the linked implementation commit, not current code. New timings or generated
answers need not be identical. The original evidence files are separate from
the repository; hashes below are consistency checks, not external signatures.

| Evidence | SHA-256 |
| --- | --- |
| blind.json | 07a3123fc192a78d37e2ce871e8aaa6662453d282aa216b9a9b97a2717b94ef8 |
| validation.json | 5a1a7125a65da4702b908d08136da83c7ce83fa46bab5365059217ad191cc741 |
| regression.json | 32849ead0585e5c2a2d0d90db3f0b7b972938c3956325e464c46fa138c2e6f45 |
| confirmation.json (second set replay, not blind) | d30091238c7ea6f0861a0119ad8523c8e5ea0c4f0938904ebcf56a4c6b31bb08 |
