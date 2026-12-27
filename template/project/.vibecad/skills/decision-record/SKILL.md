---
name: decision-record
description: Create, modify or supersede a decision record in docs/decisions/. Use whenever a choice about the product's design is made, changed or reversed (not tooling, CI or GitHub settings); a hard choice with several options starts with trade-study.
---

# Decision records

One file per decision: `docs/decisions/NNNN-kebab-slug.md`, `NNNN` zero-padded and equal to the id number (`D12` is `0012-...`). Copy `docs/decisions/TEMPLATE.md`.

**Scope.** Decisions are about the product: requirement trade-offs, architecture, parts, geometry, materials, firmware behaviour, and fabrication or assembly choices that affect the design. The test: *would this still matter if the project moved to another repo, CI system or template?* If not, it is not a decision, and it goes here instead:

- template updates, CI, bot and GitHub settings: the PR description or commit message;
- follow-ups and temporary workarounds: `docs/next-steps.md`;
- why a setting has its value: a comment beside the setting;
- releasing although a release rule fails: `docs/waivers.toml` (the `release` skill).

**Header** (YAML front matter): `id`, `title`, `status` (proposed | accepted | superseded | reversed | deprecated), `date` (YYYY-MM-DD), `supersedes`, `superseded_by`, `requirements` (ids that exist in `docs/requirements.md`), and optionally `scope: process` (see Existing process records).

**Body:** Decision, Why, Rejected (what was considered and why not, so nobody re-proposes it), History.

- **New:** next free number. Link requirements it serves.
- **Modify:** edit in place and add a dated line under History saying what changed and why. `git log` on the file is the full trail.
- **Supersede or reverse:** write the new decision with `supersedes: [Dn]`; in the old one set `superseded_by: [Dm]` and status `superseded` (or `reversed`). Both sides must agree: the lint checks it.
- **Existing process records** (written before this scope rule) are kept, not deleted or moved. When the engineer agrees, add `scope: process` to the header and a History line: the index lists them apart and release notes leave them out. Records with `waives:` (the older form of a release waiver) still apply and are listed there without any edit.
- Skip process records when reading decisions before a design change.
- Never delete a decision or rewrite its reasons to look different in hindsight.

After any change run `./vibecad decisions` (regenerates the index `docs/decisions/README.md`) and `./vibecad check decisions`.

## Done when

- `./vibecad decisions` has regenerated the index.
- `./vibecad check decisions` passes (both sides of a supersede agree).
- The History line says what changed and why; no reason was rewritten.
