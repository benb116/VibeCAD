---
name: bench-results
description: Turn physical test results (measurements, photos, print fits, serial logs) into a bench note in docs/bench/ and propose updates to parameters, checks, requirements or decisions. Use when the engineer reports or pastes results from the bench. Choosing between options is trade-study; recording the choice is decision-record.
---

# Bench results

Bench notes are **reference material**, not a new system: they hold what was measured on real hardware so the design, the parameters and the virtual checks can be corrected against it. Nothing in CI parses them. A requirement that only a bench can verify says `manual` and names the note.

1. **Write the note** as `docs/bench/YYYY-MM-DD-topic.md` from `docs/bench/TEMPLATE.md`. Put photos and raw data (CSV, logs) next to it in `docs/bench/YYYY-MM-DD-topic/` and link them with relative paths.
2. **Pin down what was tested.** The commit or release tag the hardware was built from (`git describe`), the board revision, the print settings and material, firmware version, instruments and their known error. If the engineer doesn't know the commit, ask; "the board I ordered" means a release tag, find it with `./vibecad status`. Never guess.
3. **Record what happened, not what was expected.** Method (enough to repeat it), results as a small table with units and the number of samples, and the spread, not only the mean. Photos get a caption saying what to look at. Keep the engineer's own words for anything subjective ("snaps in with a click, loose after ten cycles").
4. **Compare with the intent.** For each result say which requirement (`R<n>`), parameter (`src/system.toml` key) or decision (`D<n>`) it bears on, and whether it passes, fails or is inconclusive. A failed or marginal result is the useful kind; say so plainly.
5. **Propose the follow-ups, don't bury them.** End the note with a short "Follow-ups" list, then act on the ones the engineer agrees with:
   - a measured dimension or tolerance that differs from the model: change the parameter (with a comment naming the note), not the part file;
   - a result that makes a check too loose or too tight: change the check's threshold, or add the check, and say why;
   - a requirement that now has evidence: update its "Verified by" column to cite the note;
   - a decision the result undermines: use the `decision-record` skill to modify or supersede it. Don't edit an accepted decision silently.
6. **Don't overwrite old notes.** If a test is repeated, write a new dated note that links the earlier one. A note's mistakes are corrected by a dated "Correction" line, not by rewriting.

Raw files over a few MB (video, scope captures) don't belong in git: link where they are kept.

Run `./vibecad check` before committing if parameters, checks or decisions changed.

## Done when

- `./vibecad check` passes (when parameters, checks, requirements or decisions changed).
- The bench note is in `docs/bench/`, dated, and links any earlier note it repeats.
- Every update you proposed (parameter, check, requirement, decision) is either applied or listed for the engineer, none left implicit.
