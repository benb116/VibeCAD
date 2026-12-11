# Keeping a project on track

The template should make the hardware process easy to follow, not just document it. That means at any moment the engineer (and Claude) can see where the project is, what's missing before the next step, and what to do next. The checks that enforce it should guide, not block for no reason: every gate can be waived, but a waiver is written down.

## The lifecycle

The same loop at every scale. A hobbyist goes round it with `proto` builds; a startup adds EVT, DVT and PVT builds with stricter gates.

| Phase | What happens | Done when |
| --- | --- | --- |
| **1. Kickoff** | Problem, users, constraints, budget; tool, vendor and workshop choices | `README.md` says what it is; `project.toml` filled in; first requirements drafted |
| **2. Requirements** | R1..Rn with how each will be verified | Every must-have requirement names a check or a manual procedure (even if not written yet) |
| **3. Concept** | Trade studies for the big choices; system architecture; shared parameters | Architecture decisions accepted; `overview/system.md` written; `params/system.toml` has the cross-domain values |
| **4. Design** | Schematic, layout, parts, firmware, in small PRs | All checks green; every part has an MPN and stock; no `proposed` decisions left; the build's gate passes |
| **5. Build** | Tag, order (by hand), receive, assemble, bring up | The build issue's checklist is done up to "assembled" |
| **6. Test and learn** | Bench tests against requirements; notes, photos, data | Each tested requirement has a result in `docs/bench/`; problems are issues or decisions; next build planned |

Then back to 4 for the next build. Quick one-off checks (printing a bracket to test a fit) happen any time in phase 4 and only need a bench note.

## How the template keeps you on it

### 1. A status report that's always current

`tools/status` (and a `/status` skill) reads the repo and reports:

- the current phase and the last and next build (from tags and the open build issue);
- requirements with no check, failing checks, or no result from the last build;
- decisions still `proposed`;
- parts with no MPN, out of stock, end-of-life or over the cost target;
- what the next build's gate still needs;
- a suggested next step ("R4 has no check: add one, or mark it manual with a procedure").

CI writes the same report into the README's status section as a documentation output, so the front page of the repo is never stale. A Claude Code session-start hook prints it, so every session starts knowing where the project stands.

### 2. One issue per build

Each cohesive build gets a GitHub issue (from an issue template, opened by the `/build` skill) and a milestone, with a checklist that walks the build from start to finish:

```
Build v1.0.0-proto.2
- [ ] Scope: which requirements and decisions this build is meant to test
- [ ] Gate passes (release dry run)
- [ ] Tagged and released
- [ ] Ordered: boards, parts, prints   (by hand; link quotes and order numbers)
- [ ] Received and assembled           (assembly notes in docs/bench/)
- [ ] Brought up: power, programming, first firmware
- [ ] Tested against the scoped requirements (results in docs/bench/)
- [ ] Learnings: issues opened, decisions recorded, next build planned
```

PRs during design are linked to the build's milestone, so "what's left before we can order" is the milestone view. The release workflow links the GitHub Release back to the issue.

### 3. Gates, enforced at tag time

`.github/gates.toml` says what each stage requires before the release workflow will publish a tag. The template ships sensible defaults per process level:

| Gate | `proto` | `evt` | `dvt` | `pvt` / release |
| --- | --- | --- | --- | --- |
| All checks pass, fab packages build | ✓ | ✓ | ✓ | ✓ |
| Every part has an MPN and is in stock | ✓ | ✓ | ✓ | ✓ |
| No `proposed` decisions |  | ✓ | ✓ | ✓ |
| Every must-have requirement has a check or procedure |  | ✓ | ✓ | ✓ |
| Every requirement verified on the previous build, or waived by a decision |  |  | ✓ | ✓ |
| Production-intent parts only (no NRND/EOL, second sources noted) |  |  | ✓ | ✓ |
| Assembly and test procedures written |  |  |  | ✓ |

A gate that fails tells you exactly what's missing. To go ahead anyway, add a decision record that waives it (`status: accepted`, `waives: [gate name]`); the release notes list every waiver.

`project.toml` sets the level:

```toml
[process]
level = "hobby"     # hobby: proto builds and a release; startup: proto, EVT, DVT, PVT
```

### 4. Guardrails on every PR

- **PR template:** what changed physically, which requirements and decisions it touches, which build it's for.
- **Record checks in CI:** decision headers are valid and links resolve; requirement IDs referenced anywhere exist; every new part has an MPN and a sourcing row; a change to `params/system.toml` re-runs every domain that reads it.
- **The review bot** posts the 2–3 diff images and a short summary that names the requirements affected.

### 5. Claude follows the same process

- `CLAUDE.md` tells Claude to read the status first, keep to the current phase, record decisions as it makes them, and end each session by updating `next-steps.md` and naming the next step.
- The skills map to the phases (`/kickoff`, `/requirements`, `/trade-study`, `/part-selection`, `/build`, `/bench-results`, `/status`), each finishing with what the next one needs.
- When asked to do something out of order (start layout before requirements exist), Claude says what's missing and offers to fill it, rather than refusing or silently skipping.

## Keeping it light

- Hobby level asks for little: checks pass, parts are buyable, builds are tagged.
- Nothing here is a separate tool: it's GitHub issues, milestones, tags, CI and markdown, so it works without the platform and a person can follow it by hand.
- Gates are waivable with a written reason, so the process never traps a project.
