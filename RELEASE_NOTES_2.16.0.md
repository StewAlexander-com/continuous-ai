<!-- release-title: v2.16.0: Open Aida in your browser -->
# Open Aida in your browser

Download and extract the source archive or update your checkout. Install Python 3.11 to 3.13 and [Ollama](https://ollama.com/download), then start Ollama. Run setup once from the project folder. Choose option 1 for a smaller model or select an installed model.

| System | Setup | Open or reopen |
| --- | --- | --- |
| macOS | `bash setup.sh` | Double-click **Aida.command** |
| Windows PowerShell | `.\setup.ps1` | Double-click **Aida.cmd** |
| Linux | `bash setup.sh` | Run **`bash run.sh`** |

Keep the first launcher window open. Closed your tab? Use the same launcher again. It opens the running workspace without starting another memory writer. If Aida stopped, it starts a new server. Bookmark the launcher, not the temporary address. A new tab does not restore unsent text or redraw the previous transcript. Choose **End session** to finish a conversation before stopping Aida with Ctrl+C.

The browser includes local speech controls, file attachments, memory correction, source inspection, past-conversation receipts and encrypted transfer of selected records. For terminal chat use `bash run.sh chat` or `.\Aida.cmd chat`.

**Upgrading:** Close older sessions and back up your profile before first use. New saves persist memory IDs and source metadata that older versions may not read. Do not downgrade in place. Attribution is not a guarantee of accuracy or review. See the [migration guide](https://github.com/StewAlexander-com/continuous-ai/blob/v2.16.0/MEMORY_IDENTITY.md).
