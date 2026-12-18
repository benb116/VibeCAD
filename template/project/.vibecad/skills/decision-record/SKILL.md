---
name: decision-record
description: Create, modify or supersede a decision record in docs/decisions/. Use whenever a design choice is made, changed or reversed; a hard choice with several options starts with trade-study.
---

# Decision records

One file per decision: `docs/decisions/NNNN-kebab-slug.md`, `NNNN` zero-padded and equal to the id number (`D12` is `0012-...`). Copy `docs/decisions/TEMPLATE.md`.

**Header** (YAML front matter): `id`, `title`, `status` (proposed | accepted | superseded | reversed | deprecated), `date` (YYYY-MM-DD), `supersedes`, `superseded_by`, `requirements` (ids that exist in `docs/requirements.md`).

**Body:** Decision, Why, Rejected (what was considered and why not, so nobody re-proposes it), History.

- **New:** next free number. Link requirements it serves.
- **Modify:** edit in place and add a dated line under History saying what changed and why. `git log` on the file is the full trail.
- **Supersede or reverse:** write the new decision with `supersedes: [Dn]`; in the old one set `superseded_by: [Dm]` and status `superseded` (or `reversed`). Both sides must agree: the lint checks it.
- **Waive a release rule for one release:** a decision with `waives: [stock]` (any built-in rule or a project rule id from `.github/release-rules.toml`; the table in the `release` skill lists them) and `release: v1.0.0-proto.2` in its header. Why it is acceptable goes in Why. It applies to that tag only and the release notes list it. Write one only when the engineer has decided to release anyway.
- Never delete a decision or rewrite its reasons to look different in hindsight.

After any change run `./vibecad decisions` (regenerates the index `docs/decisions/README.md`) and `./vibecad check decisions`.

## Done when

- `./vibecad decisions` has regenerated the index.
- `./vibecad check decisions` passes (both sides of a supersede agree).
- The History line says what changed and why; no reason was rewritten.
