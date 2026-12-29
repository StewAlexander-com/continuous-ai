<!-- release-title: v2.17.0: A messaging-style chat, model routing and iPhone access -->
# A messaging-style chat, model routing and iPhone access

You can now test a model before switching, follow a document review as it runs and optionally chat from your iPhone while Aida runs on your Mac.

**New install:** download and extract the [v2.17.0 source archive](https://github.com/StewAlexander-com/continuous-ai/archive/refs/tags/v2.17.0.zip), then follow [Try Aida](https://github.com/StewAlexander-com/continuous-ai/blob/v2.17.0/README.md#try-aida).

**Already use Aida?** Extract this version into a separate folder and run the [upgrade wizard](https://github.com/StewAlexander-com/continuous-ai/blob/v2.17.0/README.md#upgrade-wizard). It previews what it will copy and asks first. Keep your old folder as a backup.

## Conversation

- **Chat reads like a messaging app.** Both sides have bubbles and times, the thread fills the window, and attach, message and send share one compact box. The colors and Aida's ribbon stay.
- **Two judgments, kept apart.** Before a careful reply, Aida is prompted to ask what her view of the question may be missing. When one word may hold two judgments, such as "was it the right call?", she is prompted to test whether they come apart before splitting them. To turn this off, set `dials: { enabled: false }` in `config.local.yaml`. [How it works](https://github.com/StewAlexander-com/continuous-ai/blob/v2.17.0/docs/dials.md)
- **A better sense of time.** Aida gets a fresh clock each turn, and sees when memories were saved and when articles say they were published.

## Models

- **Optional routing.** A fast model answers most messages, and a slower, stronger one takes hard questions and attachments. Words that suggest health, money, legal or safety stakes get more care. Routing is off unless you choose it in setup (option 2b) or on the **System** page.
- **Switch models in the browser.** Test a choice before saving it, or go back to the previous one.

## Documents

- **Quote check.** Aida compares direct quotations with the text she extracted and withholds the draft if one does not match. A match confirms wording, not interpretation.
- **Live progress** while she prepares a document reply.

## Mac and iPhone

- **Dock app** for macOS 14 or later, optional. The Dock app and the standard Mac and Linux web launchers restart the chat server after a crash.
- **Pair an iPhone** over Tailscale, off by default. [Setup and privacy](https://github.com/StewAlexander-com/continuous-ai/blob/v2.17.0/docs/iphone.md)

## Known limits

- The two-judgments prompt passes its offline tests, but its effect on replies has not been measured on a local model.
- The new chat layout was checked in Chromium with sample messages. It has not been checked in Safari, in Firefox or on an iPhone.
