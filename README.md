<picture>
  <source media="(max-width: 600px)" srcset="docs/readme-assets/hero-mobile.jpg">
  <img src="docs/readme-assets/hero.jpg" alt="Aida. Intelligent enough to remember. Humble enough to reconsider. A local AI assistant with memory you can inspect and correct." width="1000">
</picture>

# Aida · Continuous-AI

**A local AI assistant with memory you can inspect and correct.**

Tell Aida you prefer short answers with one example. Next time, ask for two. Open **Memory** to see what changed. When you review a document together, you can check her quotes against the text and ask what would change her mind. A local model generates replies on your computer.

**Aida** is the assistant. **Continuous-AI** is the project that provides its memory, reply checks, and chat interface.

[See how it works](#a-conversation-that-can-continue) · [Try it](#try-aida) · [Upgrade wizard](#upgrade-wizard) · [Privacy](#what-stays-on-your-computer) · [Evidence](#what-the-tests-show) · [What’s new](#release-highlights) · [Website](https://www.honest-aida.ai/)

**Open or reopen Aida** after [one-time setup](#try-aida): double-click **Aida.command** on Mac or **Aida.cmd** on Windows. On Linux run **`bash run.sh`**. Closed the browser tab? Use the same launcher again, not a bookmark to the temporary address.

## Who is Aida for?

Aida is made for people who question, investigate and reflect. Try one of these questions with your own material.

**Writers and journalists**

Attach an interview transcript. Ask “What did the mayor say about the deadline? Quote the exact words and show me where they appear.”

**Researchers and educators**

Attach a study or a chapter. Ask “Which passages support the author’s conclusion? Where does the author express doubt?”

**Legal and financial analysts**

Paste two versions of a clause or two earnings forecasts. Ask “What changed between these versions? Show the wording or figures side by side.”

**Engineers and problem solvers**

Describe a proposed fix and the evidence behind it. Ask “What are we assuming about the cause? What observation would prove us wrong?”

**Consultants and decision makers**

Save a project constraint. When it changes, correct it and open Memory. Ask “What deadline do you remember for this project? What did I tell you originally?”

**Independent thinkers**

Describe a choice and the two options you see. Ask “What assumption do both options share? If we let it go, what else could we try?”

A matching quote confirms the wording. Check the original for context, especially when a scan is hard to read. Aida can miss details or misinterpret a passage. Review saved information in Memory before relying on it.

Your chats and memories stay on your computer by default. [Review privacy settings](#what-stays-on-your-computer) or [learn how document checks work](#reviewing-documents).

## How Aida compares with other AI assistants

Aida runs on your computer. You can see what she remembers, correct it and revisit conclusions as evidence changes.

| Assistant | Returning to a project | Checking a source |
| --- | --- | --- |
| Aida | [Inspect and correct local memories.](https://github.com/StewAlexander-com/continuous-ai/blob/main/README.md#a-conversation-that-can-continue) | [Check her quotes against text extracted from your document.](https://github.com/StewAlexander-com/continuous-ai/blob/main/README.md#reviewing-documents) |
| ChatGPT | [Personalize replies with memories or past chats.](https://help.openai.com/en/articles/8590148-memory-faq) | [Follow citations in web search results.](https://help.openai.com/en/articles/9237897-chatgpt-search) |
| Claude | [Search past chats or use remembered context.](https://support.claude.com/en/articles/11817273-using-claude-s-chat-search-and-memory-to-build-on-previous-context) | [Review sources cited in web searches.](https://support.claude.com/en/articles/10684626-enabling-and-using-web-search) |
| Gemini | [Use past chats to personalize replies.](https://support.google.com/gemini/answer/15637730?hl=en) | [Explore related links and files when available.](https://support.google.com/gemini/answer/14143489?hl=en) |

*Reviewed December 31, 2026. Links open documentation. Features vary by plan, region and settings.*
### When another assistant may be a better choice

- **Quick setup or limited hardware.** A hosted assistant runs without a local model.
- **Complex reasoning.** A larger cloud model may outperform one your computer can run.
- **Specialized tasks.** Look for built-in web search, media creation or connections to your workplace tools.

**Using both?** Find a new study with web search. Bring it to Aida and ask, “Which passage would change our earlier conclusion?” Check the context even when the wording matches.

> Part of being honest is recognizing when someone else may be better suited to help.

## A conversation that can continue<a name="what-aida-does"></a><a name="architecture"></a>

<picture>
  <source media="(max-width: 600px)" srcset="docs/readme-assets/chat-mobile.png">
  <img src="docs/readme-assets/chat.png" alt="Sample Chat view. Aida recalls a preference for short answers with one example. The user asks for two examples instead." width="860">
</picture>

*Chat and Memory show Aida’s actual interface with sample messages and a sample preference. The replies are scripted for this illustration.*

<details>
<summary>See the saved preference in Memory</summary>

<picture>
  <source media="(max-width: 600px)" srcset="docs/readme-assets/memory-mobile.png">
  <img src="docs/readme-assets/memory.png" alt="Sample Memory view showing the updated preference for two examples with Correct and Forget buttons." width="860">
</picture>

Open **Memory** to check the entry. Choose **Correct** to edit it or **Forget** to remove it from active memory. Earlier backups may still contain it.

</details>

<picture>
  <source media="(max-width: 600px)" srcset="docs/readme-assets/memory-story-mobile.svg">
  <img src="docs/readme-assets/memory-story.svg" alt="Remember a preference, inspect its source, correct mistakes and ask what evidence could change Aida’s mind." width="1000">
</picture>

| What you want | What Aida provides |
| --- | --- |
| Less repetition | Saved facts and preferences that can carry into later sessions |
| A way to fix mistakes | Plain-language corrections and commands to inspect saved memory |
| Help with your own files | Review documents, logs, workbooks, slides, ebooks, email and scanned text |
| A way to question saved conclusions | Records that can explain a conclusion, objections to it, and reasons to reconsider it |
| Chat on your own computer | Local models for replies and background review by default |

Aida saves information for later conversations without retraining the model. Model training is available as a separate advanced feature.

**Curious how she works inside?** The [code map](docs/code-map.md) shows how a message travels through her and what each file does.

### How Aida uses time

Ask “How long since my last message?” or “When did you save those two memories?” Aida uses the computer’s local clock for dates and compares elapsed time across time zones and daylight saving changes. She can use “yesterday” in conversation and a calendar date for a source or deadline. Ask for either format or both.

The two most recent chat exchanges are timed in memory. At session end Aida saves the final user message and reply times with the local session record. Older sessions may have only an end time. A memory’s save time can differ from the time of the event it describes.

For articles, Aida looks for labeled publication and update dates near the beginning of the text, including pasted articles, and selected HTML metadata. These are source claims. Ambiguous numeric dates, missing labels and conflicting dates can leave the timing uncertain. Uploading an article does not make it current.

### Mutualism<a name="mutualism--the-third-option"></a>

**Aida is built around mutualism:** you contribute context and judgment, and Aida contributes suggestions you can question and correct. It can also ask for your help when a conversation gets difficult: when Aida is unsure of a view she has just reached, and the case for and against it is evenly balanced, she shows which way she leans and what gives her pause, and asks whether you agree. You can agree, give your own view or skip, and she tells you what she did with your answer. She asks rarely, a few times a session at most, in the browser and the terminal. The iPhone page does not show these questions yet. The aim is for both contributions to improve the work. That benefit has not yet been measured, and the design makes no claim about AI consciousness.

## Try Aida<a name="quickstart"></a><a name="platform-support"></a>

**Already use Aida?** Start with the [upgrade wizard](#upgrade-wizard) to keep your memories and settings.

**New to Aida?** Install **Python 3.11–3.13** and [Ollama](https://ollama.com/download), then start Ollama. Download and extract the [latest release](https://github.com/StewAlexander-com/continuous-ai/releases/latest) or clone this repository. Open a terminal in the project folder.

| Platform | Set up once | Open or reopen every time |
| --- | --- | --- |
| macOS | `bash setup.sh` | Double-click **Aida.command** or use the [Dock app](#aida-in-the-mac-dock) |
| Windows | `.\setup.ps1` in PowerShell | Double-click **Aida.cmd** in Explorer |
| Linux | `bash setup.sh` | `bash run.sh` |

Setup installs dependencies. Choose **1** for lightweight chat and review or **3** to use an installed model. Keep Ollama running for replies. For an optional ribbon shortcut, run `.\Aida.cmd shortcut` in PowerShell on Windows or `bash run.sh shortcut` on Linux. Find **Aida** in Start or your applications menu and pin it if you like. [Desktop shortcut help](docs/readme-guide.md#desktop-shortcuts)

If you started Aida in a terminal, keep that window open. Repeating the launch opens a new tab on the same running profile; it does not restore drafts or redraw the previous conversation. If the server stopped, the launcher starts it again. If your browser does not open, copy the private address from the original launcher window. Do not share it. On Mac, `bash run.sh` also works if Finder cannot start the file.

When chat opens, try these one line at a time:

```text
Remember that I prefer short explanations with one example.
Explain what a local AI model is.
```

Check **Memory** to see what was saved. Use **End session** to finish your conversation, then Ctrl+C in the first launcher window to stop the server. Prefer terminal chat? Run `bash run.sh chat` or `.\Aida.cmd chat` after stopping the browser server.

### Aida in the Mac Dock

After setup, run `bash run.sh dock` in your Aida folder to build, pin and open **Aida**. This optional step requires macOS 14 or later and Apple’s Command Line Tools. Click the icon again to reopen the running workspace. The upgrade wizard refreshes the app if it points to the folder you selected. If you move Aida manually, quit the app and repeat the command in the new folder.

If the chat server crashes, the Dock app and the standard Mac and Linux web launchers restart it and open a fresh tab. Saved memory stays on disk. Unsent text and unfinished turns can be lost. Use **Quit Aida** from the Dock or **Ctrl+C** in the terminal to stop recovery. [How recovery works](docs/readme-guide.md#automatic-crash-recovery)

### Use Aida from an iPhone

[Pair an iPhone over Tailscale](docs/iphone.md) to open the Mac’s chat from a Home Screen icon. The phone address stays the same when Aida restarts. **End session** on the phone saves the conversation and quits Aida on the Mac. Click the Dock icon to start again. Phone access, launch at login and closed-lid operation are separate options, all off by default.

<a name="upgrade-aida"></a>

## Upgrade wizard

1. **Stop Aida.** End your session, then press Ctrl+C in the launcher window or choose **Quit Aida** in the Mac Dock. Keep your old folder as a backup.
2. **[Open the latest release](https://github.com/StewAlexander-com/continuous-ai/releases/latest)**, download **Source code (zip)** under Assets, and extract it into a **new, separate folder**. The wizard is included. Skip normal setup.
3. **Start the wizard** from the new folder. Double-click **Upgrade Aida.command** on macOS or **Upgrade Aida.cmd** on Windows. On Linux, run `bash setup.sh --upgrade`.
4. **Choose your old folder** by number or paste its path. Check the profiles and models, then type `y` and press Enter to copy.
5. **Check Memory** when Aida opens. On Linux, run `bash run.sh` first. From now on, use the regular launcher in the new folder.

If double-clicking fails, run `bash setup.sh --upgrade` on macOS or `.\setup.ps1 --upgrade` in PowerShell. If interrupted, rerun the wizard in the same new folder. See [recovery and custom installations](docs/readme-guide.md#moving-from-an-older-folder).

### Switch local AI models

Open **System** and choose installed chat and review models. Use **Test selection** for a short sample reply without conversation history. **Save models** ends the current session and keeps saved memory. To switch back, choose **Load previous pair** and save.

For a model you don’t have yet, expand **Download another Ollama model**, enter a new library tag and confirm the download. Progress is shown per layer. Downloading leaves your saved choices unchanged. For a compatible local server, load the model in that server and choose **Recheck** in Aida.

<a name="commands"></a>

<details>
<summary><strong>Terminal chat commands</strong></summary>

| In the conversation | Purpose |
| --- | --- |
| `:help` | List available commands |
| `:setup` | Check model and file-reader status |
| `:read ~/notes.txt` | Attach a local file you choose |
| `:more` | Continue a directory listing or search |
| `:why` | Inspect saved model conclusions, when available |
| `:recall` or `:recall last` | Check completed chats against local records. [Inspect sources and verify receipts](docs/audited-recall.md). |
| `:theme dark` | Change the terminal appearance |
| `exit` | End the session |

To correct a saved fact, tell Aida what is wrong and what it should remember instead. If it shows a numbered list, choose the fact you want to correct. See the [practical guide](docs/readme-guide.md) for more on setup, memory, voice, and commands.

</details>

## Reviewing documents

Choose **Attach file** (the paperclip beside the message box) and send a question, or send just the file for a summary. The default limit is **50 MB per attachment**. Open **Supported files** under the composer to see the file types. Terminal chat uses the same readers with `:read <path>`. To change the limit, set `max_attach_mb` in `config.local.yaml` and restart Aida.

Long documents run as a background job. Aida reads every section of the extracted text, combines the notes for your question and gives one answer. Each progress bar measures the current step. A dense book may take a long time on a local model. Keep the launcher running. You can reload the tab, reopen the workspace or stop the review between steps before saving begins. One review runs at a time. Terminal `:read` also reviews the full extraction when you submit a question or press Enter.

The answer uses condensed notes for long files, so individual details can be lost. Aida reviews the text she can extract. She cannot interpret charts, diagrams or other visual relationships. The review reports limitations such as missed OCR frames and partial iWork extraction. Encrypted files need an unlocked copy. Very large expanded archives and excessively repeated data may be rejected before review.

### Readers and source locations

| Input | What Aida reads and can cite |
| --- | --- |
| TXT, MD, Markdown, RST, Python and shell scripts | Text by line. Scripts are never run. |
| LOG, SYSLOG, OUT, syslog, messages, dmesg and rotated logs | Lines, including common numbered logs and gzip logs such as `auth.log.1.gz`. Expanded logs must fit the attachment limit. |
| YAML, YML, XML, TOML, JSON, JSONL and NDJSON | Full text for review, with field paths or record lines for memory. YAML aliases are not expanded and XML entities are not fetched. |
| INI, CFG, CONF, properties, systemd service files and Linux files such as hosts and fstab | Lines with section context where available |
| CSV and TSV | Rows, with column labels when detected |
| XLSX, XLS, ODS and Numbers | Sheets and cell ranges. XLSX formulas are shown as text. Other formats may contain cached values. No recalculation. |
| Word DOCX and DOC, OpenDocument ODT, RTF | Paragraphs, lines or table rows |
| PowerPoint PPTX and PPT, OpenDocument ODP | Slide text, tables and speaker notes where available |
| HTML, HTM and EPUB | Local text in reading order, with paragraphs and EPUB spine positions. Remote resources are skipped. |
| EML and Outlook MSG | Selected headers and one message body. Attachments and embedded messages are excluded. |
| PDF, PNG, JPEG, JPG, TIF and TIFF | Page text or recognized image text by frame. Check OCR results against the original. |
| Apple Pages and Keynote | Partial text objects from single-file iWork archives. Object identifiers do not imply slide order. For layout or missing content export to DOCX, PPTX or PDF. |

After upgrading, run `python -m pip install -r requirements.txt` in Aida’s virtual environment or repeat setup. Install **Tesseract** for scanned PDFs and images and **LibreOffice** for legacy DOC, PPT and older iWork files. On macOS these are available through `brew install tesseract` and `brew install --cask libreoffice`. On Debian or Ubuntu use `sudo apt install tesseract-ocr libreoffice`. On Windows put Tesseract on PATH and install LibreOffice in its default location, or set `AIDA_SOFFICE` to the executable. Conversion runs headlessly in a temporary profile with macros disabled. Format support depends on the installed converter. Use trusted files.

### Document memory

The local review model can select useful passages or structured values from each supported document. It can choose none. Aida shows the selected text and its source location. Look in **Memory → Model conclusions** or ask about the topic later. Ranking and archival affect recall. Redact credentials and private data before attaching logs, mail or configuration files. The complete text may reach the conversation even when the memory selector skips sensitive fields.

During **Weighing document evidence**, Aida considers what each selected passage might imply, tests objections and looks for evidence that would change her view. She can keep a short tentative interpretation alongside the original excerpt. If the model cannot produce a usable assessment, the excerpt can still be saved. Set `deliberation_enabled` to `false` to skip these extra model calls.

Ask a follow-up like “Compare the Westmere inventory figures. What do they imply?” to have Aida reconsider up to two matching active excerpts together. That comparison informs the reply. Aida treats her background knowledge as a plausibility check. She flags matching wording in other files and possible disagreements over negation or numbers. Files can share an underlying source, and a repeated claim can still be wrong.

To record your own view, send **I confirm** or **I dispute** followed by the exact saved passage in a separate message. For example, `I dispute “The museum catalogued 637 amber specimens in 2017.”` updates matching active excerpts. A later message can change your view. Feedback stays in the local profile and is excluded from memory exports. Open **Memory → Model conclusions** to inspect the evidence. Even a supported claim stays open to revision.

The default `osmosis_promotion_budget` allows two new items per session across automatic memory channels. Set `document_osmosis_enabled` to `false` to turn off passage selection. Ordinary chat history and session summaries still apply. Remove credentials and private data before sharing files. Use `:forget-doc filename.ext` in terminal chat with the same profile to withdraw document beliefs. This groups files by name and leaves the transcript intact.

### Checking quotations

**Quote check** compares direct quotations in a review with the original extracted text before displaying the reply. It also runs on explicit document follow-ups while the latest attachment remains in the conversation window. Matching runs locally, tolerates layout differences and labels approximate OCR matches. A match confirms wording only. Aida can still misinterpret a real quote, miss a quotation or give an incorrect paraphrase.

If a quotation fails to match, Aida does not argue for or against what it says. She says why in her own words, describes those topics only from a high level, flagged as not backed by evidence, and gives no overall verdict. That text is checked before you see it. If it repeats the unverified wording or adds another unverified quotation, or `quote_general_view_enabled` is off, she shows her draft without the points that rested on the unverified quotations instead. If nothing stands apart from them, she withholds the whole draft. **Quote not found in source** opens such a reply. The quote check below it lists each wording she could not find, the page she cited and the closest text in the extraction, so you can compare it with the original. That wording is shown to you and is not kept in the conversation, graded or learned from. The check covers wording, not reasoning: a general remark can still lean on a point she could not verify. **Partial text** flags missing material. **Condensed notes** means Aida summarized sections for her reply. The checker still searches the available extraction. **Session memory budget reached** limits which passages can be saved for later.

### Considering the source

Each review includes a local source check. Aida looks for a byline or publisher, methods, references and draft or withdrawal notices near the start and end of the extracted text. She also flags incomplete extraction and PDF OCR. These checks can miss details. Aida can use the available clues to question a source’s expertise, incentives or sampling method. A claimed identity or an official-looking layout cannot authenticate a publisher.

Aida can mark an individual passage **Well supported within scope** when the document names a source and her local model identifies a relevant method or reference that backs the passage. This is a judgment about the evidence available in the document. Aida answers directly within that scope and stays open to correction. A material disagreement prompts a fresh check of the affected claim. A byline, headings, repeated copies or a high agreement rate alone cannot earn this label.

**Memory → Model conclusions** shows the source check alongside each saved excerpt. When you confirm or dispute a passage, the display updates an illustrative 95% Wilson range for your agreement with that document. With one confirmation in two reviews the range is 9–91%, which shows how little two observations establish. Aida counts each distinct active claim once per matching text extraction, even across renamed copies. Changing the extracted text starts a separate history. Archived and withdrawn records drop out.

The range describes feedback under an independent sampling assumption. Reviews are self-selected and may be related, so the range cannot establish how likely a claim is to be true. Without feedback Aida leaves the range blank. Source checks and feedback stay local and are omitted from memory exports. Earlier memories without a source profile show an unknown source.

## What stays on your computer<a name="configuration"></a>

Open **Source & identity** on a memory to compare its original source with its latest correction.
For a local metadata inventory, run `python bootstrap.py memory provenance --json`.
See [Memory identity and migration](MEMORY_IDENTITY.md) before using a pre-existing profile.

For the optional [Phase B shadow review](PHASE_B.md), use `python review_phase_b.py`
in the installed environment. This isolated exercise does not change chat memory.

For [Phase C: read-only memory selection](PHASE_C.md), run `python review_phase_c.py`.
Try a question, inspect the reasons for inclusion or exclusion, and replay its receipt.

<picture>
  <source media="(max-width: 600px)" srcset="docs/readme-assets/local-flow-mobile.svg">
  <img src="docs/readme-assets/local-flow.svg" alt="By default, messages, selected files and saved context stay on your computer. Setup downloads need internet access. Optional cloud review sends your question and Aida’s reply to Perplexity." width="1000">
</picture>

By default, chat, saved memory, and background reply checks stay on your computer after setup. Downloads, updates, and optional voice setup can use the internet. Protect saved conversations and backups as you would other personal files.

**Cloud review is optional and off by default.** If you enable the Perplexity critic, Aida sends your question and its reply to Perplexity for review. The chat model still runs locally: Aida rejects connections to model servers on other machines.

Aida does not browse websites. For a web page, paste the relevant text or save it locally and attach the file. Aida blocks requests it recognizes as asking it to read a URL. That check does not catch every unsupported claim.

## What the tests show<a name="does-it-actually-work"></a><a name="why-its-different"></a>

In an earlier test, a small model invented the contents of web pages it could not open, even when instructed not to. The chart shows how often it correctly refused those requests.

<picture>
  <source media="(max-width: 600px)" srcset="docs/readme-assets/url-probe-mobile.png">
  <img src="docs/readme-assets/url-probe.png" alt="Earlier llama3.2 prompt-only test on one machine. Correct refusals for placeholder, README and source-code links were 21/24, 8/24 and 4/24. A separate software check blocked 24 of 24 tested requests. Neither test measures overall accuracy." width="1000">
</picture>

Those results led to a check in the code that blocks recognized requests to read a URL before they reach the model. It passes all **24 request combinations** in the automated test. This tests the URL check, not the accuracy of other replies.

An earlier nine-case test reported **20% invented-answer failures without guard instructions and 0% with them** across five runs of `llama3.2`. The harder link tests above show why **0% on a small test does not mean “never wrong.”** It is not yet clear whether saving model conclusions improves later answers. [Evidence, methods, and limits](docs/readme-evidence.md).

## Proposed direction: auditing cloud models<a name="future-auditing"></a>

**Not built yet.** This is a proposal for a research mode, one of Aida's purposes alongside conversation, not a replacement for it.

**The idea.** Aida could check the answers of cloud AI models the way she checks her own: by the evidence behind each claim, not by how confident the answer sounds. A model that runs on your computer and changes only when you change it makes a steady reference point. Cloud models can change without notice; a fixed local auditor can show when their answers drift.

**Why Aida fits.** She already grades replies with a separate critic, checks quotations against sources, keeps model conclusions apart from what you told her, and logs every decision so it can be reviewed. An auditor needs the same habits, pointed outward.

**How it would work**

- **A separate, opt-in mode**, never part of chatting with Aida. Her chat stays local-first.
- **It sends only test questions.** Never your memory, profile or conversations.
- **A private question set** you write: questions with known answers, pairs of differently worded questions that should get the same answer, questions built on a false premise that a careful model should challenge, and claims that a source can confirm or refute.
- **Code checks first.** Matching a known answer, comparing paired answers and spotting an accepted false premise need no model's judgment.
- **A local judge only where code cannot decide**, such as unsupported claims. The judge comes from a different model family than the model being audited, and its verdicts are labeled as judgments, kept apart from the code checks.
- **Every question, answer and verdict goes in an append-only log** with the model name and date. Rerunning on a schedule shows drift over time.
- **The auditor is tested too.** Known-bad answers are planted in the log, and the checks must flag them before any other result is trusted.

**Limits, stated up front**

- **It sees behavior only.** It cannot inspect a cloud model's internals or training.
- **A smaller judge cannot grade reasoning beyond its own ability.** It can catch an answer that is unsupported, inconsistent or contradicted by a source; it cannot certify that a hard argument is sound.
- **A model grading its own family shares its blind spots.** In this project's own testing, a small model rated its own invented reply 0.9 out of 1. Verdicts should rest on something checkable: a source, a contradiction, a changed answer.
- **Capable models may behave differently when they recognize a test**, so question sets need to vary and stay private.
- **Agreement between models proves little.** Disagreement is the useful signal: it marks where to look.

**First use:** a personal research platform for comparing and tracking the cloud models Aida's author uses. Publishing results would need public methods and reproducible question sets, and comes later if at all.

## Release highlights

- [v2.18.1](RELEASE_NOTES_2.18.1.md) removes a preset name and leaves folder search off on new installations. If Aida saved the wrong name, correct it in **Memory**.
- [v2.18.0](RELEASE_NOTES_2.18.0.md) helps you check a disputed quote by showing the closest passage Aida found.
- [v2.17.0](RELEASE_NOTES_2.17.0.md) lets you test a model before switching and optionally pair your iPhone with Aida on your Mac.

## Explore further<a name="recent"></a><a name="deep-dives"></a><a name="contributing"></a>

| If you want to… | Start here |
| --- | --- |
| Set up a smaller model or find a command | [Practical guide](docs/readme-guide.md) |
| Understand what is saved and how it changes | [Memory design](docs/design/memory-layering.md) · [Correction design](docs/corrigibility.md) |
| See how a message travels and what each file does | [Code map](docs/code-map.md) |
| Inspect tests and their limits | [Evidence guide](docs/readme-evidence.md) |
| Follow development | [Releases](https://github.com/StewAlexander-com/continuous-ai/releases) |
| Report an issue or contribute | [Contributing](CONTRIBUTING.md) · [Issues](https://github.com/StewAlexander-com/continuous-ai/issues) |

## License and author<a name="license"></a>

[MIT License](LICENSE) · Copyright © 2026 Stewart Alexander.

Created by [Stewart Alexander](https://www.stewalexander.com/). Project website: [honest-aida.ai](https://www.honest-aida.ai/).
