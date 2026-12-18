# Changelog fragments

A template change that reaches projects adds **one file here**, `changelog.d/<short-name>.md`, instead of editing
`template/project/.vibecad/docs/changelog.md`. The file is the entry: one bullet (a leading `- ` is added if you leave it
out), saying what changed and **Action needed:** what, or "none; `copier update` brings it".

Why: every PR used to add a line at the top of the same list, so merging one made the next conflict. A new file never
conflicts. The Release workflow (`tools/changelog.py roll`) moves the fragments, newest first, into the new version's
section of the changelog, deletes them, and regenerates `.vibecad/manifest.json`.
