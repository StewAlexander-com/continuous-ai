# Auditing past-conversation recall

Ask “What do you remember about our past conversations?” or enter `:recall`.
Use `:recall last` for the newest completed thread only. An unavailable latest
transcript is **not** replaced with an older thread. The browser and terminal
use the same [record reader](../recall.py). The browser can answer these requests
with inference stopped. The standalone terminal path needs no chat session.

## Read a result

1. Each numbered item is derived from the prompt field of a completed local
   transcript pair. A greeting or comparison label is a rule-based description,
   not a verbatim quote. A file marker establishes only that an attachment was
   recorded, not that it was understood. Model replies, beliefs, generated
   insights, restore instructions and the open conversation are not evidence.
2. **Show excerpts** displays eligible question wording up to the first question
   mark. An excerpt can be personal. Filtering is conservative, not a guarantee
   of anonymization. Some interactions may be operator tests. A recorded prompt
   does not establish the speaker's identity or the truth of the premise.
3. **Check sources** shows the thread ID, recorded thread-end timestamp (not a
   turn timestamp), relative transcript filename, physical line number starting
   at one, SHA-256 of that JSONL line excluding its CR/LF, and omissions. The
   digest covers the entire prompt/completion pair, not just the displayed text.
4. **Recheck records** regenerates the view from the current profile. **Save
   audit JSON** saves only the displayed report, excerpts if enabled, source
   references and fingerprints. Keep it private. A saved report can outlast
   corrections and removal of a fact. No automatic receipt archive is created.

## Verify outside the browser

From the same checkout and profile, using its Python environment:

```sh
python bootstrap.py memory recall
python bootstrap.py memory recall --last
python bootstrap.py memory recall --excerpts --json
python bootstrap.py memory verify-recall aida-recall-example.json
```

Replace the example filename with a downloaded receipt. Use the same
`SEEDLING_DB_PATH` or `--profile NAME` as the originating instance. A test
profile and the normal profile are different. The verifier never opens a file
named by a receipt entry; it rebuilds locators from the current state's thread IDs.

- **match (0)**: the current representation reproduces the saved report.
- **invalid (1)**: the report does not match its own fingerprint or is malformed.
- **changed (2)**: coverage or records differ. This can be normal after a new
  session, a correction, a missing file or profile change. It is not proof of tampering.
- **unsupported (2)**: this version cannot be verified by the current reader.

To cross-check a particular row without importing Aida, select its local filename
and physical line yourself. Do not trust paths supplied by a stranger.

```python
from hashlib import sha256
from pathlib import Path
import json

path = Path("logs/transcript_REPLACE_WITH_THREAD_UUID.jsonl")
line_number = 1  # use the numbered item's actual locator
with path.open("rb") as source:
    raw = next(row for n, row in enumerate(source, 1) if n == line_number)
print(sha256(raw.rstrip(b"\r\n")).hexdigest())
# Review json.loads(raw)["prompt"] locally. Do not publish the full transcript.
```

For the report fingerprint, remove the top-level `fingerprint` field, serialize
the remaining object using Python `json.dumps(obj, sort_keys=True, ensure_ascii=True,
separators=(",", ":"))`, encode as UTF-8, and hash with SHA-256. Hashes support
reproducibility, not proof of authorship, protection against someone replacing
both files, or a claim that the underlying conversation was true.

## Scope and exclusions

The reader considers at most eight recent thread entries, two eligible items
per thread and six items overall. It rejects symlinks, noncanonical IDs, invalid
pair schemas, duplicate JSON keys, malformed records, more than 100 rows or more
than 512 KiB per transcript. It skips quarantined/emergent threads, repeated IDs,
superseded and internal turns, search content, document bodies, and follow-ups
after restricted context. Only records already linked from this profile qualify.
Omission counts mix reasons at the thread and prompt levels, not counts of people.
Missing evidence is not evidence that a conversation never happened.

Active facts are counted separately, not offered as proof of what someone said.
Edit them in Memory. Removing a fact does not erase historic logs, exports, backups
or prior snapshots. Current transfers omit transcript history. Broad recall is
not general semantic search: other, more specific questions can still reach a
model and should not be considered verified unless a source panel appears.

## Ten-pass review and regression contract

Run `python test_recall.py` from the checkout. All fixtures are synthetic.

| Pass | Alternative or assumption challenged | Required result |
|---|---|---|
| 1 | Intent matching might swallow ordinary chat | Variants work; unrelated questions, pasted blocks and directives remain ordinary input. |
| 2 | Restored instructions or model summaries could count as history | Only transcript prompts support conversation claims; active facts are separate. |
| 3 | Scanning all logs could mix profiles | Foreign, invalid, quarantined, emergent and duplicate IDs do not generate claims. |
| 4 | The previous available thread might be silently substituted | Empty, missing and latest-only states report their limits. |
| 5 | Attached material might be repeated | Attachment metadata only; no content, search results or restricted follow-ups. |
| 6 | A correction might resurface stale details | Known sensitive and superseded examples stay out; question text requires opt-in. |
| 7 | Corrupt data could still look authoritative | Bound work and reject malformed, duplicate-key, non-pair and oversized records. |
| 8 | A label alone might be mistaken for proof | Recompute line digests independently; reject altered reports and detect changed evidence. |
| 9 | Asking about memory might create new memory | Terminal lookup does not call inference, log a model call or append messages. |
| 10 | Browser and terminal might disagree | Verify locally without inference or speech; test preview and recheck after source removal. |

The original failure was a scope error: a system prompt containing restoration
instructions and a model-derived insight was used to answer a factual history
request without transcript retrieval. A stronger prompt would still let the model
invent evidence. The narrow lookup keeps normal chat intact and has a testable
invariant: every numbered claim must resolve to a source in the active profile.
