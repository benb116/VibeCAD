# Updating from the template

This project was made from the VibeCAD template. The version it came from is `_commit` in `.copier-answers.yml`. When the template gets new checks, workflows, skills or fixes, `copier update` brings them in as a normal reviewable PR. Tell Claude "update the template" and the `template-update` skill does the steps below; this page is the same process for a person.

## Automatic update PR

The `Template update` workflow (`.github/workflows/template-update.yml`) runs on Mondays and from the Actions tab ("Run workflow", optionally with a tag). If the VibeCAD repository has a newer `vX.Y.Z` tag than `_commit`, it runs `copier update --skip-answered --trust --defaults --vcs-ref <tag>` on the branch `template-update` and opens one PR (`Update template v<old> -> v<new>`; later runs refresh the same PR) whose body lists the setup answers that changed or are new (see "Setup questions" below) and the changelog entries between the two versions.

- **Conflicts** are committed as inline markers, listed in the PR body, and the PR is a draft. Tell Claude "update the template" (skill `template-update`, it picks up the existing branch) or follow the steps below, then mark the PR ready.
- **One-time setting:** Settings > Actions > General > "Allow GitHub Actions to create pull requests".
- **Token:** with `BOT_TOKEN` (or the App) CI runs on the update PR. Without it the PR opens with the workflow's own token, says so in its body, and CI waits until you push a commit to the branch. An update that changes `.github/workflows/` can only be pushed with a token that may write workflow files (fine-grained PAT with Workflows read/write, classic PAT with `workflow`, or an App with Workflows permission); otherwise the run fails with a message saying so, and you update by hand.
- Nothing merges by itself. Close the PR to skip a version; the next run reopens one for the newest tag.

## When to update

- When `.vibecad/docs/changelog.md` upstream has something you want (a new check, a CI fix, a skill).
- Between releases of your own hardware, not in the middle of one. Merge or park open PRs first: an update touches `.github/`, `.vibecad/` and the skills, and conflicts with anything else that edits them.
- Before you tag a release, if CI behaviour or the release checks changed upstream.
You are never forced to: a project stays on its version for as long as it works.

## Updating a project made before v0.2.0 (the `src/` layout)

v0.2.0 moved the design into `src/` and the template's files into `.vibecad/`. `copier update` cannot move your files, so run the migration first, from the project root on a clean branch:

```sh
curl -fsSL https://raw.githubusercontent.com/benb116/VibeCAD/v0.2.0/migrations/0.2.0-layout.py -o /tmp/migrate.py   # or copy it from a VibeCAD checkout
python3 /tmp/migrate.py            # git mv's your sources into src/ and the generated files into src/<discipline>/generated/; prints what it did
git commit -am "Move to the src/ layout"
copier update --skip-answered --trust --vcs-ref v0.2.0      # asks only agent_harnesses (which agents you use), the one question that is new
./vibecad agents && ./vibecad check
```

The script touches only your files: `electrical/`, `mechanical/`, `firmware/` into `src/` and `params/system.toml` into `src/system.toml`, `generated/` into `src/electrical/generated/` and `src/mechanical/generated/`, `docs/overview/` into `docs/architecture.md` and the `src/<discipline>/README.md` files. The template's own files (`tools/`, `.agents/skills/`, `.claude/skills/`, the agent files, `docs/template/`, `scripts/`) are left for `copier update` to replace; delete any that remain afterwards (`git rm -r tools docs/template scripts`). Note any scripts or docs of your own that mention `tools/build`: the command is now `./vibecad`.

## Setup questions: not asked twice

`.copier-answers.yml` holds your answers to the questions from `copier copy`. `copier update` without a flag asks all of them again (your answer is the default, so Enter keeps it). Use **`--skip-answered`** (`-A`) instead:

| Saved answer | `-A` | `-A --defaults` (no terminal) |
|---|---|---|
| still valid in the new template | kept, not asked | kept |
| the new template removed or renamed that choice, or its validation fails | **asked again** (Copier drops the saved answer first) | **replaced by the template's default, silently** |
| a question the template added | asked | template default |
| a question the template dropped | not asked, removed from the file | same |

So `-A` never asks what has not changed. The only risk is the unattended form: a replaced answer (for example a multi-select that loses one entry) is not announced by Copier. `python3 .vibecad/answers_diff.py` (standard library only) compares `.copier-answers.yml` with git's last commit and lists every answer that changed, was added or was removed; the update workflow puts it in the PR body. If one is wrong, redo the update with `-d question=value`. Checked against Copier 9.19.1 (what `requirements-dev.txt` pins).

## What an update does

Copier regenerates the old template version and the new one from your recorded answers, takes the difference between them, and applies that difference to your files. Only what the **template** changed is applied. What you changed is kept; where both changed the same lines you get a conflict.

## Steps

1. **Read the changelog** for the versions between yours and the target ([`changelog.md`](changelog.md) after the update, or upstream before it). Look for entries marked **action needed**.
2. **Clean tree, new branch from up-to-date `main`:** `git switch -c template-update-<version>`. Run `./vibecad check template` too: it warns about files in `.vibecad/` you changed by hand (against the hashes in `.vibecad/manifest.json`), which the update would overwrite or conflict on.
3. **Run it:** `copier update --skip-answered --trust --vcs-ref <tag>`. Your saved answers are kept and not asked again; Copier asks only the questions that are new or whose saved answer the new template no longer accepts. In a script or an agent session (no terminal) add `--defaults`: those few questions then take the template's default, and `python3 .vibecad/answers_diff.py` lists which. To set an answer yourself, add `-d question=value` (a new default for an old question is *not* applied: your saved answer wins). `--pretend` shows the plan without writing. See "Setup questions" below.
4. **Resolve conflicts.** Files with `<<<<<<<` markers (`git status` shows `UU`). Rule of thumb:
   - Files that are yours (`project.toml`, `src/system.toml`, `docs/requirements.md`, decisions, `docs/waivers.toml`, KiCad, `src/mechanical/`, `src/firmware/`): keep your content, take any new keys or sections.
   - Files that are the template's (`.vibecad/`, `vibecad`, `.github/`, `docs/vendors/`; `.claude/`, `.agents/skills/`, `CLAUDE.md`, `.mcp.json`, `.codex/`, `.gemini/` are generated by `./vibecad agents`): take the template's version, unless you changed it on purpose (look at `git log -p` for the file and for a comment beside the change; if neither says why, you probably should not have).
   - `src/*/generated/`: take either side; CI rewrites it.
5. **Regenerate the agent files:** `./vibecad agents`, then check as below. `CLAUDE.md` (if you use Claude Code) should be only the `@AGENTS.md` import; your own lines belong in `AGENTS.md` outside the `<!-- vibecad:begin -->` ... `<!-- vibecad:end -->` block, which `./vibecad agents` rewrites from the new `.vibecad/agents-base.md` ([agents.md](agents.md)).
6. **Check:** no conflict markers left; `./vibecad check` passes. A new failure usually means the template got stricter; fix the project (or accept an ERC/DRC finding in `src/electrical/checks.toml` with a reason). If the template itself is wrong, wait for the upstream fix instead of patching `.vibecad/`.
7. **Commit and open a PR** titled `Update template v<old> -> v<new>`, listing conflicts and how you resolved them.
8. **Wait for CI.** See below.
9. **Merge** like any other PR.

## What CI does on an update PR

On a PR from the same repo, the Build workflow regenerates `src/*/generated/` and pushes it as a `Regenerate outputs for <sha>` commit, always with the workflow's own token. GitHub starts no run for a push made with that token, so the commit does not repeat the checks, and nothing waits for approval:

- The same job runs `./vibecad check` on the bot commit right after pushing it, and posts the `checks` status on that commit, so the PR goes green with no approval and no token.
- `BOT_TOKEN` and the App are not used for this commit (a push by them would start a run that cancels the one still checking the tree). They remain for the Template update PR (see above).

If a ruleset blocks the workflow token from pushing to PR branches, allow it there; do not swap in a PAT.

Do not push empty commits or close and reopen the PR to retrigger. Pull the bot commit before you push your own changes to the branch.

## If it goes wrong

- **`Destination repository is dirty`:** commit or stash first.
- **Conflict markers in a file you do not understand:** take the template's version, finish the update, and look at the file's history afterwards.
- **The template itself is wrong or confusing:** tell Claude "send template feedback"; the `template-feedback` skill drafts an issue on benb116/VibeCAD for you to approve.
- **You resolved something badly:** nothing is merged yet. `git switch main && git branch -D template-update-<version>` and start over.
- **Update after a long gap:** do it in one go; Copier handles several versions at once. If the diff is too large to review, step through intermediate tags (`--vcs-ref` each in turn, one PR per step).
- **Changing a choice** (print service, distributors): `copier update --skip-answered --trust -d print_service=jlc3dp`, and say why in the commit message. Write a decision record only if the choice affects the product (a print service or distributor usually does; see the `decision-record` skill). The board house is a `project.toml` value (`[electrical] board_house`), not a question: edit it there and run `./vibecad rules`.
- **Project from a template that predates `.copier-answers.yml`:** not updatable; re-create answers by `copier copy` into a scratch folder and diff by hand.
