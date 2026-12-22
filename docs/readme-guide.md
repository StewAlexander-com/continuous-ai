# Aida practical guide

[← Back to the README](../README.md)

Aida opens in your local browser, not on a hosted chat website. Repeat the [same launcher](../README.md#try-aida) whenever you close the tab. For terminal chat use `bash run.sh chat` or `.\Aida.cmd chat`.

## Automatic crash recovery

On macOS and Linux, `bash run.sh` and `bash run.sh web` supervise the local chat server. The standard Mac **Aida.command** uses the installed Dock app when it belongs to the same folder. Commands with extra options, terminal chat, setup, upgrades and memory administration run once.

- If the server crashes, the launcher retries after 1, 2, 4 and 8 seconds. A minute of stable operation resets the retry count. If the failures continue, run `bash run.sh web` in the installation folder to see the errors.
- A recovered server opens a new private browser address. Close the old tab. A reset cannot restore unsent text, unfinished work or the previous live chat. On the desktop, **End session** finishes a conversation and leaves the server available. On a [paired iPhone](iphone.md), it saves and quits Aida.
- **Quit Aida** in the Dock menu or press **Ctrl+C** in the launcher terminal to stop. Closing a tab leaves the workspace running. After restarting your computer, launch Aida again unless you enabled [open at login](iphone.md#open-at-login).
- The watchdog handles process exits. A server that is still running but unresponsive may need a manual restart.

### Optional Mac launcher

Run `bash run.sh dock` after setup on macOS 14 or later. If Swift is unavailable, install Apple's Command Line Tools with `xcode-select --install`. This builds `~/Applications/Aida.app` with the project's icon, pins it to your Dock and opens the installation's default profile. The Dock may briefly disappear while refreshing. The upgrade wizard rebuilds the existing app when it belongs to the selected folder. If the rebuild fails, quit Aida and repeat the Dock command in the new folder. For custom profiles, use your regular terminal command.

The Dock app checks for local Ollama when configured for that backend. It can start an installed Ollama server on the default loopback port if the port is free. It only stops an Ollama process it started itself. For a custom server or port, use the terminal launcher.

## Desktop shortcuts

After setup, run the command in the Aida folder. No administrator access is needed.

- **Windows** — Run `.\Aida.cmd shortcut` in PowerShell. Find **Aida** in Start and pin it to the taskbar if you like. Aida can refresh its own links and standard Aida shortcuts to `Aida.cmd` on the desktop, in Start or on the taskbar. Custom commands are left alone. If Windows keeps a stale pin, unpin it and pin the new Start shortcut.
- **Linux** — Run `bash run.sh shortcut` to add **Aida** to your applications menu. Pin it from there. Aida leaves manually edited desktop entries alone.

Setup and successful upgrades refresh matching shortcuts without adding pins. If an update fails, use the regular launcher in the new folder. The browser and terminal keep their own application icons. Aida’s ribbon identifies its shortcut and the local chat tab.

## Moving from an older folder

Follow [Upgrade Aida](../README.md#upgrade-aida). Always select a trusted installation. The preview shows what Aida will copy. Personal settings can contain local API keys, and logs can contain private conversations.

- The upgrade copies the standard database, named profiles, logs, snapshots, deliberation and correction records. Each profile's care cues travel with its database. It carries over `config.local.yaml` and common older preferences for models, language model settings, voice, theme, document memory and search, plus any routing settings that differ from the new defaults. Check any other edits you made directly in `config.yaml` against the new defaults.
- The previous folder remains your fallback. Code, virtual environments, `.env`, trained adapters, training data and optional voice binaries stay there. Reinstall optional voice support in the new folder if needed. Ollama keeps its own model library.
- If you use a separate `SEEDLING_DB_PATH`, back it up and make a separate copy before starting the new version. Point the new launcher at the copy. The folder wizard stops when this environment variable is set.
- For a Git checkout updated in place, back up the profile **before** updating, run ordinary setup again and press Enter to keep the models. Skip the copy wizard.
- If you already installed dependencies in a clean destination, preview with `bash run.sh upgrade "/path/to/old Aida" --dry-run` or `.\Aida.cmd upgrade "C:\path to old Aida" --dry-run`. Remove `--dry-run` to confirm the copy.
- Close both launchers during migration. Very old versions may lack profile locks. The wizard refuses to merge existing profiles or follow linked files. If you return to the old version, open its original folder only. New changes stay in the new folder.

### Recover an interrupted upgrade

1. Keep the old folder. If the upgrade fails, check free space and folder permissions. Close both launchers and run **Upgrade Aida** again in the same new folder. A normal failure rolls back automatically.
2. If the process stopped while moving files, Aida blocks normal startup. The next upgrade verifies the interrupted copy and moves it aside before offering another preview. A dry run leaves it in place. Recovery may need room for another full copy.
3. If verification fails or someone edited the new files, preserve both folders and use a fresh download. Never remove `.aida-upgrade-pending` by hand. After confirming Memory and settings, you can remove the reported `.aida-upgrade-recovered-…` folder. It can contain private data and API keys.

A failed model settings write leaves the conversation open. If ending the conversation fails, Aida attempts to restore the original settings. If the restore itself fails, check the message for the location of the saved original before restarting.

For an offline check with dependencies installed, run `python -m unittest -v test_upgrades test_upgrade_hardening` in the project environment. The tests create temporary installations, interrupt child processes at each move and check recovery, including a second failure during rollback. They simulate storage errors and unavailable models. They do not simulate physical power loss or hardware failure.

Model choices apply to the installation, including named profiles. Test a new tag before saving. The test checks that a model returns text, without evaluating answer quality. The previous pair can be loaded again while those models are installed. The wizard never deletes a model. A stopped download may leave partial data in Ollama.

## Faster replies with routing

On a Mac with 32 GB or more, choose option **2b** in setup to turn on two-tier routing: `qwen3:30b-a3b` answers most turns, `gemma3:4b` (already used for review) gives quick replies to plainly easy messages, and `qwen3.8:27b` (about 19 GB) answers hard questions. Setup offers to download any routing model that is missing; if you decline, Aida answers those turns with the chat model and says so. Aida picks the model for each message herself. `:deep <question>` is an optional override. Routing settings live under `routing:` in `config.local.yaml`; see `config.yaml` for every option.

## Start with a smaller model

Choose option **1** in setup for `llama3.2` as both chat and review model. Setup asks before downloading a missing model. Smaller models can be less capable.

Install Python 3.11–3.13 and Ollama, and start Ollama. From macOS or Linux, with Python 3.12 installed:

```bash
git clone https://github.com/StewAlexander-com/continuous-ai.git
cd continuous-ai
bash setup.sh
bash run.sh
```

For a one-run override, stop the server and use `bash run.sh --model llama3.2` with the model already installed. Reopening an existing server keeps its current settings.

The setup script deliberately selects Python 3.11–3.13. A newer Python version is not automatically supported by this script. Download size, available RAM, and response speed depend on the chosen model and hardware; this README does not establish a universal minimum-RAM figure.

### Shells and Windows

Use `bash run.sh` from zsh, fish or bash without activating the virtual environment. On Windows run `.\setup.ps1` in PowerShell once, then double-click **Aida.cmd**. No WSL is required.

For setup trouble, confirm that Ollama is running, that the model exists locally, and that the selected Python version is supported. `:setup` in a conversation reports backend and file-reader status.

## First conversation and saved memory

The following commands are for terminal chat. In the browser use **System** for diagnostics and **Memory** for saved facts.

```text
Remember that I prefer short explanations with one example.
Explain what a local AI model is.
:help
exit
```

Start a second session and ask about your preference. The point is to check that context is available across sessions, not to assume every answer will obey it perfectly.

| Outside chat | Purpose |
| --- | --- |
| `bash run.sh` | Start a normal session |
| `bash run.sh --model llama3.2` | Use a smaller model for this run |
| `bash run.sh status` | Inspect saved state and configuration |
| `bash run.sh forget` | List persona facts without deleting them |
| `bash run.sh snapshot` | Save a manual state snapshot |
| `bash run.sh fresh` | Start without restoring prior context |

`fresh` is not a private or no-save mode. It changes how the session starts; it does not delete earlier storage or promise that the new conversation leaves no state behind.

To remove a persona fact, list facts first, then use `bash run.sh forget INDEX` with the index you intend to remove. Removing a current fact does not erase copies in old snapshots, logs, or backups. To correct instead, explain the mistake and replacement in the conversation. If the runtime cannot identify the intended fact unambiguously, it offers a numbered selection.

Aida keeps user-supplied facts separately from model-derived conclusions. In this design, a saved “belief” means a model-generated conclusion kept for later use, not a claim about consciousness. Those conclusions go through an objection/revision process and can retain dissent. `:why` / `:belief <id>` expose a stored summary of basis, limits, and conditions for reconsideration when those fields exist—not a hidden reasoning transcript. [Correction design](corrigibility.md).

## Files and optional features

- **Files** — Attach a document in the browser or use `:read <path>` in terminal chat. Aida automatically reviews all extracted text in sections and combines the notes. Browser progress shows each stage. [Document limits, OCR and document memory](../README.md#reviewing-documents).
- **Website content:** paste the text or save it as a local file. The normal chat runtime does not browse the web. Recognized requests to read a URL are intercepted by a code check; it does not catch every possible unsupported claim.
- **Voice:** `bash setup_voice.sh` installs optional local voice dependencies/assets. In chat, use `:voice` for status and `:voice off` to silence it. Installation can download files; playback is local once set up.
- **Search:** optional `ripgrep-all` search and scanning require installed tools, enabled flags, and allowed paths. See [contribution notes](../CONTRIBUTING.md#optional-corpus-search-rga). They are not required for a first conversation.
- **Model tuning:** optional LoRA training is an advanced Apple Silicon / MLX path requiring explicit approval and a compatible converted model. The post-training before/after evaluator is currently a stub; improved quality is not established. Ordinary saved memory does not require tuning.

## Settings and privacy

The tracked [config.yaml](../config.yaml) supplies defaults. `config.local.yaml` is a gitignored override file for personal runtime settings; commands such as `:theme`, `:enable`, and `:allow` write there. Nested mappings merge one level; lists replace rather than append. [Implementation](../localconfig.py).

The launcher reads local overrides on startup. Use `--model` to override both model choices for a single run.

The shipped configuration uses local inference and a local critic. The critic is a background review of the question and answer; its judgment can also be wrong. The configured chat model is `qwen3:30b-a3b`, and the separate local critic model is `gemma3:4b`. Local OpenAI-compatible servers are an alternative to Ollama; the supported inference adapter rejects remote endpoints.

**Cloud exception:** `critic_backend: perplexity` plus an API key sends the user query and model response to Perplexity. Material quoted from an attachment can therefore leave the machine through those messages. Keep `critic_backend: local` for the local review path. [Request construction](../critic.py).

Runtime data includes the local database, logs, snapshots, and optional ledgers. Git ignores those paths; that is not encryption or automatic deletion. Apply normal computer, account, and backup protections. See [storage.py](../storage.py) and [the ignore rules](../.gitignore) for the actual paths and persistence behavior.

## How the pieces fit

| Component | Plain-language role |
| --- | --- |
| [llm.py](../llm.py) | Connects to the local model that produces replies |
| [mcm.py](../mcm.py) and [storage.py](../storage.py) | Assemble and save context between sessions |
| [session.py](../session.py) | Coordinates the conversation and runtime checks |
| [critic.py](../critic.py) and [caution.py](../caution.py) | Review answers and adjust how cautiously later replies are framed |
| [deliberation.py](../deliberation.py) | Challenge model-derived conclusions before saving them |
| [corrigibility.py](../corrigibility.py) | Record correction information and conditions for reconsideration |

More depth: [memory layers](design/memory-layering.md), [caution design](design/caution-disposition.md), [voice and background work](design/voice-hybrid-deliberation.md), and [test evidence](readme-evidence.md).
