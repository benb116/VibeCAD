---
name: concept-brainstorm
description: Turn a rough idea into a product concept brief before kickoff - the engineer explains their thinking, you question it to refine and clarify, and the result is docs/concept.md. Use before new-project when the idea is vague, or when asked to brainstorm or validate an idea. Writing requirements and decisions is new-project.
---

# Concept brainstorm

The engineer needs very little to start a project: `copier copy` asks only for a name, and `new-project` needs one sentence of what to build. This skill is for the case where even that sentence is not there yet, or is not trusted yet ("something with LEDs and a motor", "a better plant monitor"). It is a conversation, not a form: the engineer talks, you question, and what survives becomes a short concept brief that `new-project` reads. It writes no requirements, parts or decisions. Do not pick parts or solutions here.

It works in a fresh repository (right after `copier copy`, before `new-project`) or in any agent session without one; in that case save the brief and put it at `docs/concept.md` when the repository exists.

1. **Ask for the idea in their own words, and then listen.** One open prompt: "Tell me what you're thinking about: what it is, why you want it, anything you've already imagined, however rough." Do not ask a list of questions yet. Do not guess from the repository or project name.
2. **Play it back in two or three sentences** and ask if that is right. Fix it until they say yes. Note which words are theirs.
3. **Ask follow-up questions, a few at a time (at most three per message), picking the ones the answers so far leave open.** Ask the next question from what they just said, not from a script. Cover these areas until each is answered or marked unknown:
   - **Who and why:** who uses it (the engineer, a child, a customer, a classroom)? What happens today without it? What would make it a success in one sentence?
   - **The core moment:** what does a person do with it, and what does it do back, in the single most important use? What must it never do?
   - **Size and setting:** how big, held, worn, mounted or fixed? Indoors or out, wet, hot, dropped, kept in a pocket?
   - **Power and lifetime:** mains, battery, how long between charges or swaps, always on or woken by use?
   - **Look and feel:** what should it look like when it is off? Sound, light, material, weight?
   - **Quantity and budget:** one for yourself, ten as gifts, a hundred to sell? What cost or time is too much?
   - **What exists:** the closest product or project, and what is wrong with it. If it already exists and is good enough, say so.
   - **Hardest part and biggest unknown:** what do they expect to be difficult? What would they like to test first?
   - **Tools and skill:** only what changes the concept; the full workshop questions belong to `new-project`.
   Prefer a concrete proposal to an open question ("battery-powered, a few weeks per swap, would that do, or does it need to be rechargeable?"). When an answer is vague, ask for an example or a number. When two answers conflict, point it out and ask which wins. Say plainly when something sounds hard, expensive or already solved, and why; this is validation, so do not only agree.
4. **Challenge the idea once, kindly.** Name the two or three assumptions the concept rests on (a sensor can see this, it fits that size, someone will use it twice) and the cheapest way to test each, for example a calculation, a bench test or a look at existing products. Do not run a trade study here; a choice between technical options goes to `trade-study` after kickoff.
5. **Narrow to one concept.** If the conversation produced several ideas, list them in a line each and ask which is the project and which are parked. A concept fits in a sentence: "A <thing> for <who> that <does what>, <key constraint>."
6. **Write `docs/concept.md`** in their words where possible:
   - **One-line concept** (the sentence from step 5; `new-project` uses it as `[project] description`).
   - **Why and for whom**, and what success looks like.
   - **The core use**, and what it must never do.
   - **Constraints heard:** size, power, setting, look, quantity, budget, each marked *stated*, *inferred* or *unknown*.
   - **Assumptions to test**, each with its cheapest test.
   - **Prior art:** what exists and why this is still worth building (or that it is a learning project).
   - **Parked ideas** and **open questions**.
   - **Verdict:** `ready for kickoff`, or `needs work` with the one or two answers still missing.
   Read it back to the engineer and correct it. Keep it to one page.
7. **Hand off.** If the verdict is `ready for kickoff`, tell the engineer to run `new-project` next; it reads `docs/concept.md` first, takes the description, constraints and budget from it, and asks only what the brief leaves unknown. If the verdict is `needs work`, list the missing answers and stop; do not start `new-project`. In `docs/next-steps.md`, replace or add the open line "Run /new-project ..." so the order is visible. Commit only as `[workflow] commits` allows (by default, offer and wait).

Do not fill `project.toml`, `requirements.md`, `architecture.md` or decisions from this conversation; that is `new-project`, so the engineer answers its three opening questions (autonomy, commits, workshop) there.

## Done when

- `docs/concept.md` exists with a one-line concept, the core use, constraints marked stated, inferred or unknown, assumptions with their cheapest tests, and a verdict.
- The engineer has read it and said it matches their idea.
- You told the engineer to run `new-project` next, or listed the answers still missing.
