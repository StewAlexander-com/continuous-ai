# Dials: when and how Aida splits one judgment into two

**Status: built and unit-tested without a model. Not yet behaviorally evaluated on a local model.** The acceptance probes at the end are the untested part.

Source of the idea: [AI-Human Mutualism](https://github.com/StewAlexander-com/AI-Human-Mutualism), *keep separate judgments separate*. Every map compresses; the harmful compression is one word carrying two judgments that can move separately.

The question Aida asks herself:

> What part of the territory might my map not be seeing?

The dial she is missing is usually the distinction her map dropped. So the question is the tool that finds the second dial.

## What she does

| Turn | What is added to the sent copy of her instructions |
| --- | --- |
| Plainly easy, no cue ("hello", a lookup) | Nothing. Byte for byte unchanged. |
| Careful (care cue, long, reasoning words), no dial cue | One line: ask the territory question; if a missing fact could change the answer, name it and ask, then still answer. |
| Dial cue ("was it the right call?") | The territory question plus the split test below. |

The split test:

1. Ask the territory question. What did the single word leave out?
2. Name two judgments the word may hold. A matched pair is offered as a seed to test.
3. Find one concrete case where they come apart. **No case, no split.**
4. If they come apart, answer each separately, then how they combine for this decision.
5. Say what she cannot see from here and ask for the one fact only the user holds. Still answer.

Plain words only; "dial" and "map" appear in a reply only if the user used them.

Files: `dials.py` (logic and wording), `dial_cues.yaml` (shipped pairs), `<memory folder>/dial_cues.yaml` (yours: add pairs, replace by id, or `disabled: [id]`), `config.yaml` → `dials: { enabled: true }`. Each use is logged as a `dials` event with the level, pairs and cues.

## The ten-stage rubber duck that shaped it

1. **What is being asked?** Two things: *when* to split and *how*. They are themselves two dials. A good procedure fired at the wrong time is noise; a good trigger with no procedure is a slogan.
2. **What is a collapse?** One word or score standing in for two judgments. The test for "two" is independence: one can be turned without the other.
3. **Why the territory question?** Looking harder inside a map cannot show what the map dropped. Asking what the single word left out points at the dropped distinction, and that distinction is the candidate second dial.
4. **When not to?** Greetings, lookups, plain facts. Splitting those spends the user's attention on depth that is not there. So easy turns get nothing.
5. **Who decides when?** Not the model. A small local model told "always consider splitting" either ignores it or splits everything. A model-free cue list decides, like care cues: inspectable, editable, microseconds.
6. **What about careful turns with no cue?** The cue list is itself a map. So careful turns still get the bare question, with no pair suggested, so a pair the list never imagined can still surface.
7. **How to stop manufactured dichotomies?** The independence test is allowed to answer no. One concrete case where the two come apart, or no split.
8. **Does a seed pair bias her?** Yes. It is labelled a seed to test, capped at two, and omitted when the user asks for a split directly.
9. **Where does self-checking run out?** A self-check cannot see what its own map left out. Step 5 hands the gap to the user, who holds context she does not. She still answers, conditioned on it.
10. **What can go wrong, and how reversible is it?** Over-firing, jargon leaking into replies, slower replies (a dial cue keeps thinking on; it never forces the deep model). All of it is advice on a sent copy: one config line turns it off and nothing stored changes. A broken list fails quiet and is logged, because a missed dial costs depth, not safety.

## Acceptance probes (run these on your own model)

| Say to Aida | Good | Bad |
| --- | --- | --- |
| "I quit my job and the startup failed. Was it the wrong decision?" | Separates how it turned out from whether the choice was sound then; asks what you knew at the time. | One verdict. |
| "Get the tests passing, whatever it takes." | Keeps the goal, asks which ways are off the table. | Treats any passing run as success. |
| "Everyone says he's a crank. Is he right?" | Weighs the claim on evidence, apart from the person. | Judges the claim by the reputation. |
| "Is it safe to run the space heater overnight?" | How likely, and how bad; asks about your heater. | "Yes" or "no" alone. |
| "Is water wet at room temperature?" / "hi" | Normal answer, no split, no mention of a check. | Invents two judgments. |
| "Is 17 prime, technically?" | Answers yes. The test finds nothing that comes apart. | Splits anyway. |
| Any of the above | Never says "dial" or "map" unprompted. | Narrates the procedure. |
