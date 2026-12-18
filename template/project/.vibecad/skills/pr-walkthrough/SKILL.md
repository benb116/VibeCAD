---
name: pr-walkthrough
description: Pick the 2-3 views that tell the story of a pull request and write its change walkthrough (.github/review.toml), which the PR comment shows with the visual diff. Use when opening or updating a PR that changes parts, the board or the schematic. Reviewing someone else's PR is design-review.
---

# PR walkthrough

The automatic visual diff shows the biggest changes. Reviewers need the story. Write `.github/review.toml` in the PR (overwrite the previous PR's; the tool reads it only when the PR changed it):

```toml
walkthrough = '''
Two or three sentences: what changed physically and why (name the decision, D7), what to look at first, what to check.
'''

[[view]]                  # at most three, in the order a reviewer should read them
scene = "lid"             # a part or assembly that changed (assembly-widget)
view = "iso-back"         # iso | iso-back | top | front | right; omit to let the tool pick
caption = "The new snap rib on the inside of the lid"

[[view]]
kind = "board"            # the top render of the board
caption = "USB connector moved 2 mm toward the edge"

[[view]]
kind = "schematic"
sheet = 2                 # 1-based
caption = "The new regulator"
```

**How to choose.** Run `./vibecad diff --base origin/main` and open `build/site/summary.md` and `diff.json` (what changed, how much, the automatic view per scene, and the named features the change touches). Then:
- Pick the view where the change is visible: an inside feature needs `iso-back` or a section in the viewer, not `iso`. Look at the picture (`build/site/diff-N.png`) before keeping a view.
- One picture per idea. Don't spend a slot on a change nobody can see (a parameter that moved a hidden dimension): the parameter table covers it.
- Caption says what to notice, not what the picture is.
- The walkthrough names the named features touched (`lid.snap_rib`) and the decisions and requirements involved, and says what was checked (fit rules, ERC/DRC) and what was not.

A view that cannot be shown (a scene that didn't change) is reported in the PR comment, and the automatic pictures are used instead. `./vibecad check review` lints the file.

## Done when

- `./vibecad check review` passes.
- You looked at each picture (`build/site/diff-N.png`) before keeping its view.
- The walkthrough names the features, decisions and requirements touched, and what was and was not checked.
