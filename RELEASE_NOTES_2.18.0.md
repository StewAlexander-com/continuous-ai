<!-- release-title: v2.18.0: Aida says what she can't verify, and why -->
# Aida says what she can't verify, and why

If Aida can’t verify a quote, you can now compare it with the closest passage she found. She explains the gap and keeps the unverified wording out of memory.

**Already use Aida?** Download **Source code (zip)** under Assets on the [v2.18.0 release page](https://github.com/StewAlexander-com/continuous-ai/releases/tag/v2.18.0), extract it into a new, separate folder, and run the [upgrade wizard](https://github.com/StewAlexander-com/continuous-ai/blob/v2.18.0/README.md#upgrade-wizard) from there. It previews what it will copy and asks first. Your memories, logs and settings are copied, and your old folder stays as a backup.

**New install:** follow [Try Aida](https://github.com/StewAlexander-com/continuous-ai/blob/v2.18.0/README.md#try-aida).

## Document reviews

When Aida can't find a quotation in your document, she no longer replaces the whole review with a fixed notice.

- **She explains herself.** She says in her own words why she won't argue for or against those points.
- **She stays general where evidence is missing.** She is told to speak only from a high level on those topics, flag the ideas as not backed by evidence, and give no overall verdict.
- **She shows you where to look.** The quote check lists each wording she couldn't find, the page she cited, and the closest text in the document.
- **Unverified wording stays out of memory.** It is shown to you, but not kept in the conversation, graded or learned from.
- **Fewer false misses.** A page cited in one bullet no longer limits where the next bullet's quotation is searched.

This adds one model call when a quotation fails. To turn it off, set `quote_general_view_enabled: false` in `config.local.yaml`. She then shows her draft with the unsupported points left out. [How quote checks work](https://github.com/StewAlexander-com/continuous-ai/blob/v2.18.0/README.md#checking-quotations)

## Chat

- **A sent message leaves the box at once.** It comes back only if the send fails.
- **More room** between the last reply and the message box.

## Upgrading

- The upgrade wizard's download link now opens the latest release instead of the development branch.
- Tested by upgrading v2.16.0 and v2.17.0 installations on Linux.

## Known limits

- On long documents Aida writes from condensed notes, so unverified quotations are common.
- The quote check covers wording, not reasoning. A general remark can still lean on a point she could not verify.
