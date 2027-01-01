---
name: patent-review
description: Search for patents and other prior art near this design, chart a patent's claims against it element by element, and propose changes that would avoid a match. Use when asked about patents, prior art, infringement or freedom to operate. A screen for the engineer, not legal advice. Comparing design options in general is trade-study.
---

# Patent review

Two questions that are easy to mix up. Ask which one matters if it is not clear:

- **Could this design infringe?** Only claims of patents in force (and pending applications, which may still change) count, in the countries where it is made, used, sold or imported.
- **Is this idea new, or is their patent weak?** Anything public before the priority date counts: expired patents, papers, products, hobby projects. Claims do not matter here, the whole document does.

**Limits, said to the engineer once at the start:** this is a screen that finds risks and prepares questions. It can miss patents (applications stay unpublished for about 18 months, and a word can mean something the claim alone does not show). Reports are not privileged, and knowing about a patent can matter in a later dispute, so an engineer who plans to sell should talk to a patent attorney, ideally before a large search. Never write that the design "does not infringe" or "is clear".

## 1. Say what the design does

Read `docs/requirements.md`, `docs/architecture.md`, the decisions and the source. List the features worth searching: how it works, not what it is called. Note the variant that ships: a feature in an optional build or mode counts if the shipped product can do it. Check facts in the source, not only in the decision that planned them.

## 2. Search wide

- Three to six different phrasings per feature, in the patent's vocabulary as well as yours ("rotating body", not "dreidel"), then the classification codes of the good hits, then what those hits cite and what cites them.
- Google Patents, the USPTO and Espacenet are the free sources. Use what this machine can reach. If a site refuses automated access, do not work around it: ask the engineer to open the page and paste the text.
- Log every search in `docs/patents/search-log.md`: date, source, query, what was kept and why the near misses were dropped. Include prior art that is not a patent.
- Shortlist the few that could matter. For each, take number, title, priority date, status, estimated expiry, family and pending continuations, **with the source and date of the status**. Google's status is an estimate; only the patent office's record confirms it.
- Design patents protect how a thing looks and are judged by eye, not by this method. List any that look close and say so.

## 3. Chart the claims

`./vibecad patents --new US1234567B2` makes `docs/patents/US1234567B2.toml` (and the folder, the first time), marked with the design's commit. Put the claims in its `[text]` table **word for word from the source, never from memory**. The format is in [references/report.toml](references/report.toml).

1. **Independent claims first.** Split each into elements that quote the claim, skipping nothing: `./vibecad check patents` lists any language you left out. All elements must be present for a match, so a skipped one can turn a miss into a match.
2. **Judge each element:** `met`, `unclear` or `not met`, with what the design has and the evidence (a requirement, a decision or a file). Extra features in the design do not avoid a claim that says "comprising".
   - `unclear` is an honest answer. Say in `question` what would decide it, usually how the patent's description uses a word.
   - **Keep one reading of a word through the whole claim.** If "row" is stretched to fit one phrase, it must still fit the next.
   - In a list ("A, B or C"), one alternative is enough to meet it.
   - For a `not met` that is close, say so: a court can treat a near equivalent as met.
3. **Dependent claims only below a parent that is `met` or `unclear`.** The rest cannot match; leave them out and the page shows their text. The check names any that still need charting.
4. Read the description, not just the claims, when it can be had. Put what was not read in `[notes] not_read`.

Results are worked out, not written: a claim is as good as its worst element, and a dependent claim also includes its parent.

## 4. What to change

- To avoid a claim, a change must remove an element from the **independent** claim. Changing what only a dependent claim adds leaves the parent matched.
- Write each as a `[[change]]` with `kind = "avoid"` and the judgements it would change in `sets`; the page shows the result. Say what it does to the requirements (`R<n>`) and whether a decision already rejected it. A mode left in the firmware is not removed.
- With no match, `kind = "closer"` lists the changes that would bring the design nearer, so a later decision can look here first.
- A change worth making goes to `trade-study` or `decision-record`. Do not change the design from this skill.

## 5. Hand over

Run `./vibecad patents`, which writes the index `docs/patents/README.md`. Tell the engineer the result, the one or two elements it turns on, and that `./vibecad patents --view` shows each report as a claim tree, where they can change any judgement and have the results follow. `--export <number>` writes one report as a single page, for example for an attorney. Their changes are kept in `<number>.review.toml` and win over the report: never edit or delete that file unless asked, and never change your own judgement just to agree with it.

When the design changes, `./vibecad check patents` names the evidence that changed and the elements to re-check. Re-check those, then `./vibecad patents --stamp <number>`.

If the repository is public, ask before committing reports.

## Done when

- Every search is in `docs/patents/search-log.md`, and each report names the source and date of the patent's status.
- `./vibecad patents` and `./vibecad check patents` pass, with no claim left unchecked below a parent that is not ruled out.
- The engineer has the result, what it turns on, what was not read, and that it is not legal advice.
