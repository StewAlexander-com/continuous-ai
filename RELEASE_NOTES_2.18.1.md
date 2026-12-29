<!-- release-title: v2.18.1: Aida no longer assumes who you are -->
# Aida no longer assumes who you are

Recommended for everyone. Aida no longer calls you by the author’s name. On a fresh install, you decide whether to enable document search and which folders to include.

**Already use Aida?** Download **Source code (zip)** under Assets on the [v2.18.1 release page](https://github.com/StewAlexander-com/continuous-ai/releases/tag/v2.18.1), extract it into a new, separate folder, and run the [upgrade wizard](https://github.com/StewAlexander-com/continuous-ai/blob/v2.18.1/README.md#upgrade-wizard) from there. It previews what it will copy and asks first. Your old folder stays as a backup.

**New install:** follow [Try Aida](https://github.com/StewAlexander-com/continuous-ai/blob/v2.18.1/README.md#try-aida).

## Fixed

- **Aida called every user by the author's name.** It was written into her built-in instructions. She now knows your name only if you tell her. If she saved the wrong name, open **Memory** to correct it.
- **Document search shipped turned on, with two folders from the author's computer.** It is now off, with no folders, until you turn it on. In chat, use `:enable search`, then `:allow` with a folder.
- **The upgrade wizard copied those folders into your settings.** It now keeps only search folders that exist on your computer, and turns search off if none do. Folders you added yourself are kept.

## Also changed

- Examples, tests and older notes no longer use the author's personal details.
- The recorded demo and an unused repair script were removed.
