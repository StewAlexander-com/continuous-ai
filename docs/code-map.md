# Code map

[← Back to the README](../README.md)

What each file does, and how a message travels through Aida. Read the first two diagrams to understand her. Use the [file list](#every-file) to find something.

**In every diagram:** a rectangle is ordinary code. A diamond is a decision made in code. A rounded shape is a language model writing or judging. A cylinder is stored on disk.

## The whole of Aida

```mermaid
flowchart TB
    browser["Browser<br/>local_ui/ and local_ui.py"]
    terminal["Terminal<br/>seedling.py"]
    session["One conversation<br/>session.py"]
    memory["Memory in use<br/>mcm.py"]
    chat(["Chat model<br/>through llm.py"])
    critic(["Critic model<br/>critic.py"])
    db[("Memory on disk<br/>storage.py")]
    logs[("logs/<br/>transcripts and events")]

    browser --> session
    terminal --> session
    session <--> chat
    session --> critic
    session <--> memory
    memory <--> db
    session --> logs
```

Both front doors use the same `session.py`, so memory and checks work the same way in each. The terminal shows an ordinary reply as it is written. The browser shows it when it is complete.

Local model calls go through `llm.py`. The one exception is an optional online critic (Perplexity), which is off by default and never used by the browser.

## How a message travels

```mermaid
flowchart TB
    start["Your message<br/>hidden characters removed"]
    recall{"Asking about<br/>past chats?"}
    records["Answer from saved records"]
    route["Pick a model<br/>only if routing is on"]
    code{"A correction, or a request<br/>she must not guess at?"}
    fixed["Answer in code"]
    save["Save anything you<br/>asked her to remember"]
    build["Build the prompt<br/>memory, guards, clock,<br/>caution, dials,<br/>recent messages"]
    model(["Chat model writes a draft"])
    checks["Clean the draft<br/>remove leaked reasoning"]
    extra(["Extra check<br/>only when caution is high"])
    reply["Your reply"]
    after(["Later, in the background<br/>the critic grades it,<br/>new ideas are weighed"])

    start --> recall
    recall -- yes --> records
    recall -- no --> route --> code
    code -- yes --> fixed
    code -- no --> save --> build --> model --> checks --> reply
    checks -. caution high .-> extra -.-> reply
    reply --> after
    after -. grade adjusts caution<br/>on later messages .-> build
```

| Step | Where | Good to know |
| --- | --- | --- |
| Clean the input | `inputsafe.py` | The terminal also handles commands such as `:read` here, before the model sees anything. |
| Answer from records | `recall.py` | Only for questions such as "What did we discuss last time?" No model is involved. "What do you remember about me?" goes to the chat model, which sees your saved facts. |
| Pick a model | `routing.py`, `care.py`, `dials.py` | Off until you set a deep model. When on, an uncertain quick reply is graded at once and may get a second look from the deep model. |
| Answer in code | `session.py` | Covers memory corrections, reading web links, and questions about output she was never shown. |
| Save on request | `mcm.py` | "Remember that…" is saved in your words, before she replies. |
| Build the prompt | `guards.py`, `voice.py`, `time_context.py`, `caution.py`, `dials.py` | These are added to a copy. Your stored conversation isn't changed. |
| Extra check | `verify.py` | The draft is held back until this finishes. |
| Afterwards | `critic.py`, `deliberation.py` | You don't wait for either one. |

## When you attach a document

```mermaid
flowchart TB
    file["Your file"]
    extract["Extract the text<br/>filereader.py"]
    fits{"Fits in one turn?"}
    whole["Use the full text"]
    notes(["Condense each section<br/>into short notes"])
    source["Check the source<br/>source_quality.py"]
    pick(["Pick and weigh passages<br/>worth remembering"])
    draft(["Chat model writes a draft"])
    quotes{"Every quotation found<br/>in the extracted text?"}
    ok["Show the reply"]
    general(["She rewrites it<br/>says what she can't verify,<br/>stays general"])
    recheck{"Passes the<br/>same check?"}
    cut["Show the draft without<br/>the unsupported points"]

    file --> extract --> fits
    fits -- yes --> whole --> source
    fits -- no --> notes --> source
    source --> pick --> draft --> quotes
    quotes -- yes --> ok
    quotes -- no --> general --> recheck
    recheck -- yes --> ok
    recheck -- no --> cut
```

Quotations are always checked against the extracted text, never against the notes. On a long document she writes from the notes, so quotations fail more often. If nothing in the draft stands apart from the failed quotations, or the check itself can't run, the whole draft is withheld. Any reply changed by this check isn't graded or learned from.

## What she keeps, and when

```mermaid
flowchart LR
    subgraph during ["While you talk"]
        facts["What you state<br/>and correct"]
        docs["Passages from<br/>your documents"]
    end
    subgraph ending ["When the session ends"]
        insight(["Sum up the session"])
        beliefs(["Weigh her own ideas"])
        prune["Set weak beliefs aside"]
        habits["Adjust her style"]
    end
    db[("Memory database")]
    logs[("logs/")]
    next["Loaded into the<br/>next session"]

    facts --> db
    docs --> db
    insight --> beliefs --> prune --> db
    insight --> habits --> db
    ending --> logs
    db --> next
```

What you state and what she concludes are stored separately, and weighing her own ideas never edits your facts. A belief that is set aside is archived, not deleted. Closing a tab doesn't end a session. **End session** does.

| On disk | Holds |
| --- | --- |
| `.seedling_db/` | Your facts, her beliefs, session summaries and grades |
| `logs/` | Transcripts and an event log |
| `snapshots/` | Copies of her memory state, made when a terminal session closes or when you ask |
| `deliberation_ledger/`, `corrigibility_ledger/`, `collaborate_ledger/` | How her ideas were argued, what your corrections changed, and the questions she asked when stuck |
| `config.local.yaml` | Your settings, layered over `config.yaml` |

## Every file

<details>
<summary><strong>Front doors</strong>: starting her, and what you see</summary>

| File | Purpose |
| --- | --- |
| `run.sh`, `Aida.command`, `Aida.cmd`, `Seedling.command` | Launchers |
| `setup.sh`, `setup.ps1`, `setup_voice.sh` | First-time setup, and the optional voice |
| `scripts/aida_watchdog.py` | Restarts the browser server after a crash |
| `bootstrap.py` | Shared start-up: settings, model checks, setup and upgrades |
| `local_ui.py`, `local_ui/` | Browser server, and the page it serves |
| `seedling.py` | Terminal chat and its commands |
| `aida_phone.py` | Private access from one paired iPhone |
| `inputsafe.py` | Cleans what you type or paste |
| `replcmds.py` | The one list of `:` commands |
| `ui.py` | Terminal colors and layout |
| `voicelayer.py` | Speaks replies aloud |

</details>

<details>
<summary><strong>The conversation</strong>: one message in, one reply out</summary>

| File | Purpose |
| --- | --- |
| `session.py` | Runs a conversation from start to end. Almost everything here is called from it |
| `llm.py` | Connects to local models |
| `scheduler.py` | Makes background model work wait for your reply |
| `routing.py` | Chooses the quick or deep model |
| `care.py`, `care_cues.yaml` | Words that mean a message needs care |
| `dials.py`, `dial_cues.yaml` | Asks what she may be missing, and whether one word hides two judgments |
| `guards.py` | Her standing instructions on honesty and identity |
| `prompts/` | Wording for restoring memory, grading a reply and summing up a session |
| `caution.py` | Makes her more reserved when recent replies graded poorly |
| `voice.py` | Sets her tone from measured working state |
| `time_context.py` | Gives her the clock and how long ago things happened |
| `dispositions.py` | Describes her working preferences |
| `verify.py` | Extra check on a draft when caution is high |
| `critic.py` | Grades a reply |

</details>

<details>
<summary><strong>Memory and beliefs</strong>: what lasts</summary>

| File | Purpose |
| --- | --- |
| `mcm.py` | Memory in use: loads, corrects and saves it |
| `storage.py` | Reads and writes the database |
| `schemas.py` | The shape of every stored record |
| `memory_service.py` | View, add, edit and forget |
| `memory_transfer.py` | Encrypted export and import |
| `provenance.py` | Tracks where each record came from |
| `recall.py` | Answers from saved records, without a model |
| `deliberation.py`, `live_deliberation.py` | Argue for and against an idea before it becomes a belief. The second runs it in the background |
| `corrigibility.py` | Records what would change her mind |
| `reflection.py` | Reviews old beliefs on request |
| `consolidation.py` | Lets past sessions shape her style |
| `wall.py`, `wallgate.py`, `collaborate.py` | Notice when she is stuck, limit how often she asks, and use your answer. Terminal only |

</details>

<details>
<summary><strong>Documents and search</strong>: reading your files</summary>

| File | Purpose |
| --- | --- |
| `filereader.py` | Opens a file and picks a reader |
| `attachment_formats.py` | The one list of supported formats |
| `document_extract.py` | Runs the format readers and labels each location |
| `pdfreader.py`, `docxreader.py`, `office_readers.py`, `iwork_reader.py`, `publication_readers.py`, `structured_text.py` | Format readers |
| `document_review.py` | Condenses a document that is too long for one turn |
| `document_memory.py` | Selects passages worth remembering |
| `document_quotes.py` | Checks quotations against the extracted text |
| `source_quality.py`, `article_dates.py` | Look for clues about the source and its dates |
| `rga_search.py`, `search_intent.py` | Search folders you allow |
| `security_scan.py` | Looks for exposed secrets in folders you allow |

</details>

<details>
<summary><strong>Settings, upgrades and tuning</strong></summary>

| File | Purpose |
| --- | --- |
| `config.yaml` | Shipped settings, each explained |
| `localconfig.py`, `flags.py`, `capabilities.py` | Save your settings, switch features, and list what is on |
| `model_setup.py` | Download, test and switch models |
| `upgrade.py` | Copies your data into a newer version. `Upgrade Aida.command` and `Upgrade Aida.cmd` open it |
| `tuner.py`, `tuning_facade.py`, `learning_ui.py` | Optional model tuning on Apple silicon, and its on-screen text |
| `scripts/` | Dock app, shortcuts, diagrams, demo recorder and test runner |

</details>

<details>
<summary><strong>Tests and experiments</strong>: not part of a live conversation</summary>

| File | Purpose |
| --- | --- |
| `test_*.py`, `local_ui/session.test.js` | Automated tests that need no model |
| `smoke_test.py` | One full run with a real model |
| `eval.py` | Reports on stored sessions |
| `eval_battery.py`, `eval_confabulation.py`, `eval_caution_induced.py` | Measure how often she makes things up |
| `eval_l3_ab.py`, `eval_l3_judge.py`, `eval_l3_probes.py` | Measure whether her learned style changes replies |
| `probe_url_refusal.py`, `verify_url_gate_live.py` | Measure how she handles web links |
| `admission.py`, `selection.py`, `review_phase_b.py`, `review_phase_c.py`, `verify_shadow.py`, `verify_selection.py` | Memory experiments in a separate profile |
| `kokoro_audition.py` | Listen to voices before choosing one |

</details>

## Names that are easy to mix up

| This | Is not | |
| --- | --- | --- |
| `care.py` | `caution.py` | Care reads **your message**. Caution reads **her recent replies**. |
| `voice.py` | `voicelayer.py` | The first sets tone in writing. The second speaks aloud. |
| `verify.py` | `verify_*.py` | The first runs in live chat. The others are offline tools. |
| `document_review.py` | `document_quotes.py` | The first condenses. The second checks quotations. |

## Where to start a change

| To change | Start with | Then run |
| --- | --- | --- |
| What she may claim | `guards.py`. For a rule that must always hold, use code in `session.py` | `test_guards_regression_patches.py` |
| Which model answers | `routing.py`, `care_cues.yaml` | `test_routing.py`, `test_care.py` |
| When she separates two judgments | `dial_cues.yaml` | `test_dials.py` |
| How unverified quotations are handled | `document_quotes.py` | `test_document_quotes.py` |
| The chat screen | `local_ui/` | `node --test local_ui/session.test.js` |
| A stored record | `schemas.py`, with care: it affects saved memory | `test_storage_upsert.py`, `test_upgrades.py` |

`session.py` and `seedling.py` hold about a quarter of the app's code. A change there can reach further than it looks, so run every test before opening a PR. No model is needed:

```bash
python scripts/run_regressions.py
```

The automatic checks on GitHub run only some of the test files.

This map describes structure, not proof that each part improves her answers. For that, see the [evidence guide](readme-evidence.md).
