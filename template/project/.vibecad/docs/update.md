# Updating from the template

This project was made from the VibeCAD template. The version it came from is `_commit` in `.copier-answers.yml`. When the template gets new checks, workflows, skills or fixes, `copier update` brings them in as a normal reviewable PR. Tell Claude "update the template" and the `template-update` skill does the steps below; this page is the same process for a person.

## Automatic update PR

The `Template update` workflow (`.github/workflows/template-update.yml`) runs on Mondays and from the Actions tab ("Run workflow", optionally with a tag). If the VibeCAD repository has a newer `vX.Y.Z` tag than `_commit`, it runs `copier update --defaults --vcs-ref <tag>` on the branch `template-update` and opens one PR (`Update template v<old> -> v<new>`; later runs refresh the same PR) whose body has the changelog entries between the two versions.

- **Conflicts** are committed as inline markers, listed in the PR body, and the PR is a draft. Tell Claude "update the template" (skill `template-update`, it picks up the existing branch) or follow the steps below, then mark the PR ready.
- **One-time setting:** Settings > Actions > General > "Allow GitHub Actions to create pull requests".
- **Token:** with `BOT_TOKEN` (or the App) CI runs on the PR. Without it the PR opens with the workflow's own token, says so in its body, and CI waits until you push a commit to the branch. An update that changes `.github/workflows/` can only be pushed with a token that may write workflow files (fine-grained PAT with Workflows read/write, classic PAT with `workflow`, or an App with Workflows permission); otherwise the run fails with a message saying so, and you update by hand.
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
copier update --defaults --vcs-ref v0.2.0      # asks agent_harnesses (which agents you use)
./vibecad agents && ./vibecad check
```

The script touches only your files: `electrical/`, `mechanical/`, `firmware/` into `src/` and `params/system.toml` into `src/system.toml`, `generated/` into `src/electrical/generated/` and `src/mechanical/generated/`, `docs/overview/` into `docs/architecture.md` and the `src/<discipline>/README.md` files. The template's own files (`tools/`, `.agents/skills/`, `.claude/skills/`, the agent files, `docs/template/`, `scripts/`) are left for `copier update` to replace; delete any that remain afterwards (`git rm -r tools docs/template scripts`). Note any scripts or docs of your own that mention `tools/build`: the command is now `./vibecad`.

## What an update does

Copier regenerates the old template version and the new one from your recorded answers, takes the difference between them, and applies that difference to your files. Only what the **template** changed is applied. What you changed is kept; where both changed the same lines you get a conflict.

## Steps

1. **Read the changelog** for the versions between yours and the target ([`changelog.md`](changelog.md) after the update, or upstream before it). Look for entries marked **action needed**.
2. **Clean tree, new branch from up-to-date `main`:** `git switch -c template-update-<version>`.
3. **Run it:** `copier update --defaults --vcs-ref <tag>`. `--defaults` keeps your answers. To change one at the same time, add `-d question=value` (new defaults for old questions are *not* applied automatically: your recorded answer wins). `--pretend` shows the plan without writing.
4. **Resolve conflicts.** Files with `<<<<<<<` markers (`git status` shows `UU`). Rule of thumb:
   - Files that are yours (`project.toml`, `src/system.toml`, `docs/requirements.md`, decisions, KiCad, `src/mechanical/`, `src/firmware/`): keep your content, take any new keys or sections.
   - Files that are the template's (`.vibecad/`, `vibecad`, `.github/`, `docs/vendors/`; `.claude/`, `.agents/skills/`, `CLAUDE.md`, `.mcp.json`, `.codex/`, `.gemini/` are generated by `./vibecad agents`): take the template's version, unless you changed it on purpose (look for a decision record; if there is none, you probably should not have).
   - `src/*/generated/`: take either side; CI rewrites it.
5. **Regenerate the agent files:** `./vibecad agents`, then check as below. `CLAUDE.md` (if you use Claude Code) should be only the `@AGENTS.md` import; your own lines belong in `AGENTS.md` ([agents.md](agents.md)).
6. **Check:** no conflict markers left; `./vibecad check` passes. A new failure usually means the template got stricter; fix the project (or accept an ERC/DRC finding in `src/electrical/checks.toml` with a reason). If the template itself is wrong, wait for the upstream fix instead of patching `.vibecad/`.
7. **Commit and open a PR** titled `Update template v<old> -> v<new>`, listing conflicts and how you resolved them.
8. **Wait for CI.** See below.
9. **Merge** like any other PR.

## What CI does on an update PR

On a PR from the same repo, the Build workflow regenerates `src/*/generated/` and pushes it as a `Regenerate outputs for <sha>` commit. GitHub does not start a normal run for a push made with the workflow's own token; it holds the run for approval. Two things follow:

- The same job runs `./vibecad check` on the bot commit right after pushing it, and the `checks` status for that commit is posted by this run, so the PR goes green with no approval and no token.
- If you see "approve and run" on the Actions tab, you do not have to. Approve only if `checks` is missing on the head commit.

To remove the approval step, give the bot a token that is not the workflow's own (the workflow uses the first it finds):

1. **GitHub App (preferred):** create an App with Contents: read/write on this repository, install it there, then add the repository variable `BOT_APP_ID` and the secret `BOT_APP_PRIVATE_KEY` (the generated `.pem`).
2. **Or a PAT:** a fine-grained token limited to this repository with Contents: read/write, saved as the secret `BOT_TOKEN`.

If the repository has a ruleset that blocks the bot, add the App (or the PAT's owner) to its bypass list for PR branches only. Pushes by these identities start the Build and Fab runs normally.

Do not push empty commits or close and reopen the PR to retrigger. Pull the bot commit before you push your own changes to the branch.

## If it goes wrong

- **`Destination repository is dirty`:** commit or stash first.
- **Conflict markers in a file you do not understand:** take the template's version, finish the update, and look at the file's history afterwards.
- **The template itself is wrong or confusing:** tell Claude "send template feedback"; the `template-feedback` skill drafts an issue on benb116/VibeCAD for you to approve.
- **You resolved something badly:** nothing is merged yet. `git switch main && git branch -D template-update-<version>` and start over.
- **Update after a long gap:** do it in one go; Copier handles several versions at once. If the diff is too large to review, step through intermediate tags (`--vcs-ref` each in turn, one PR per step).
- **Changing a choice** (print service, distributors): `copier update -d print_service=jlc3dp`, plus a decision record saying why. The board house is a `project.toml` value (`[electrical] board_house`), not a question: edit it there and run `./vibecad rules`.
- **Project from a template that predates `.copier-answers.yml`:** not updatable; re-create answers by `copier copy` into a scratch folder and diff by hand.
