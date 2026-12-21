# Why “Preparing reply” looked stuck

**Finding.** The document review could still be running while the browser showed an empty track. The session published a single event for the entire final answer. With no known total, the browser cleared the previous percentage and provided no visible activity indicator. The timer measured the full upload job, including extraction and review. It could not tell a user how long generation had taken.

## Five Whys

| Question | Finding |
| --- | --- |
| 1. Why did the bar look empty while the clock advanced? | [The browser](../local_ui/app.js) kept polling every 500 ms. It removed the meter value when the total was zero. The [custom styling](../local_ui/app.css) only changed opacity for this state, leaving an empty track in Chromium. |
| 2. Why did the meter lose the progress it showed during reading? | Reading has measurable units. A reply has no known final length. [ReviewJob](../local_ui.py) replaced the previous counts with the defaults of zero when the stage changed. |
| 3. Why did the job have no new measurements during generation? | [ThreadSession.chat](../session.py) sent “Preparing reply” once and then waited for the whole answer. The elapsed clock advanced independently of model activity. |
| 4. Why could the terminal receive updates while the browser waited? | The session requested streaming only when it had a callback for displaying text. Browser review used a separate progress callback and withheld provisional text, so it took the blocking path. |
| 5. Why did this survive testing? | The [CSV interface test](../local_ui/session.test.js) went straight from reading 4 of 10 characters to a finished answer. The tests never held the reply phase open to check its appearance, activity or privacy. |

## Ishikawa diagram

![Fishbone diagram connecting session, model call, browser, timing, rendering and test coverage to the empty reply track](assets/reply-progress-ishikawa.svg)

## What changed

- Stages with a known total retain measured percentages. During open-ended work, a moving segment signals a pending request. Reduced-motion mode uses stationary stripes.
- The browser can show **Waiting for model**, **Model working**, **Writing reply**, and **Checking reply** when verification runs. Model updates count nonempty stream events. Draft characters count text produced before final processing. Neither is an estimate of time remaining.
- Status messages carry counts only. Drafts, private model text and unverified claims stay out of progress messages. The normal answer and document receipt appear together at completion.
- After 30 seconds without a new progress event the panel shows the time since the last update alongside total elapsed time. A long gap can occur while a model loads or a backend buffers a response. An indicator cannot establish that a model is healthy.
- A failed stream switches to the existing non-streaming fallback with a distinct waiting label. The document upload and memory review are not repeated.

## Evidence and regression checks

A synthetic CSV with a delayed model reproduced the empty track in Chromium. The original browser received 12 status samples and presented only extraction and preparation before completion. With the fix, the same fixture showed changing counts and a visible activity segment in Chromium and WebKit. A reload resumed polling. The reduced-motion run displayed stripes without animation.

Run `python -m unittest test_document_review test_document_memory` and `node --test local_ui/session.test.js`. These cover the transition from a percentage to an unknown total, prolonged silence, resumed activity, thinking-only events, withheld drafts, verification, streaming failure and final delivery.

This analysis identifies the display fault. It does not assign the original wait time to a particular model operation or claim a faster response.
