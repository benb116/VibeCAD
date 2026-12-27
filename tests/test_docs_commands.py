"""Every `./vibecad <command>` and `./vibecad check <name>` that a skill, the generated AGENTS.md or a template doc
mentions must exist, so a command that is renamed or removed cannot stay in the guidance agents follow."""
import re

import pytest
from conftest import ANSWER_SETS, REPO, TOOLS, render
from vibecad import config

BUILD = (TOOLS / "vibecad" / "build.py").read_text()
# `./vibecad` routes these before argparse (see template/project/vibecad), so build.py does not list them.
EARLY = {"setup", "ci-env", "changes", "release-next", "publish-preview", "cleanup-preview", "guard"}
COMMANDS = set(re.findall(r'\.add_parser\("([a-z][a-z-]*)"', BUILD)) | EARLY | {"--help"}
CHECKS = set(config.BUILTIN_CHECKS) | {"fit"}   # `fit` runs in `check` only when named, and is not in BUILTIN_CHECKS
CMD = re.compile(r"\./vibecad((?:\s+[^\s`]+)*)")


def mentions(text: str):
    """(command, check names) for each `./vibecad ...` inside a backtick span; spans with {a|b} or <x> placeholders keep
    only the words before the placeholder."""
    for span in re.findall(r"`([^`\n]*\./vibecad[^`\n]*)`", text):
        for m in CMD.finditer(span):
            words = []
            for w in m.group(1).split():
                if w[0] in "{<[-" or w.startswith("--"):
                    break
                words.append(w.strip(",.;:)"))
            if not words:
                continue
            yield words[0], words[1:] if words[0] == "check" else []


def sources():
    files = sorted((TOOLS / "skills").glob("*/SKILL.md"))
    files += [f for f in sorted((TOOLS / "docs").glob("*.md")) if f.name != "changelog.md"]
    return files


@pytest.mark.parametrize("path", sources(), ids=lambda p: str(p.relative_to(TOOLS)))
def test_skills_and_docs_name_real_commands(path):
    bad = []
    for cmd, names in mentions(path.read_text()):
        if cmd not in COMMANDS:
            bad.append(f"./vibecad {cmd}")
        bad += [f"./vibecad check {n}" for n in names if n not in CHECKS]
    assert not bad, f"{path.relative_to(REPO)} mentions commands that do not exist: {sorted(set(bad))}"


@pytest.mark.parametrize("answers", ["defaults", "oshpark-avr"])
def test_generated_agents_md_names_real_commands(tmp_path, answers):
    dst = render(tmp_path / "p", ANSWER_SETS[answers])
    bad = []
    for cmd, names in mentions((dst / "AGENTS.md").read_text()):
        if cmd not in COMMANDS:
            bad.append(f"./vibecad {cmd}")
        bad += [f"./vibecad check {n}" for n in names if n not in CHECKS]
    assert not bad, f"AGENTS.md mentions commands that do not exist: {sorted(set(bad))}"


def test_agents_md_command_list_covers_the_cli(tmp_path):
    """The Commands line lists the commands by group; a command added to the CLI should be added there too,
    unless it is a CI-only step."""
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    text = (dst / "AGENTS.md").read_text()
    ci_only = {"ci-env", "changes", "publish-preview", "cleanup-preview", "bot", "mcp", "cmd"}
    missing = sorted(c for c in COMMANDS - ci_only - {"--help"} if not re.search(rf"[\s|{{`]{re.escape(c)}[\s|}}`]", text))
    assert not missing, f"commands not mentioned in AGENTS.md: {missing}"


def test_every_skill_ends_with_done_when():
    """Each skill's last section is `## Done when`: the commands that must pass and what the agent hands over, so it
    has one stopping rule."""
    bad = []
    for f in sorted((TOOLS / "skills").glob("*/SKILL.md")):
        text = f.read_text()
        heads = re.findall(r"^## .*$", text, re.M)
        if not heads or heads[-1] != "## Done when" or text.count("## Done when") != 1:
            bad.append(f.parent.name)
            continue
        body = text.split("## Done when")[1].strip().splitlines()
        if not body or not all(l.startswith("- ") for l in body):
            bad.append(f.parent.name)
    assert not bad, f"skills without a final `## Done when` bullet list: {bad}"


def test_skill_reference_links_resolve_and_are_copied_with_the_skill():
    """A skill may keep long samples in `references/`; each relative link in SKILL.md must exist, and the agents sync
    copies the whole skill folder so the file reaches the agent."""
    from vibecad.agents import files as agents
    bad = []
    for f in sorted((TOOLS / "skills").glob("*/SKILL.md")):
        for target in re.findall(r"\]\((references/[^)#]+)\)", f.read_text()):
            if not (f.parent / target).is_file():
                bad.append(f"{f.parent.name}/{target}")
    assert not bad, f"links to missing reference files: {bad}"
    files = agents._skill_files(TOOLS / "skills" / "mechanical-design")
    assert "references/skeleton.md" in files


def test_mechanical_design_skill_keeps_the_skeleton_sample_in_references():
    skill = (TOOLS / "skills" / "mechanical-design" / "SKILL.md").read_text()
    assert "```python\n# src/mechanical/skeleton.py" not in skill
    assert "(references/skeleton.md)" in skill
    ref = (TOOLS / "skills" / "mechanical-design" / "references" / "skeleton.md").read_text()
    assert "class Skeleton" in ref and "@cache" in ref
    compile(ref.split("```python\n")[1].split("```")[0], "skeleton.md", "exec")


def test_template_update_skill_looks_for_replaced_workarounds():
    """Review 2.5: a project keeps a hand-made version of what a later template added unless the update looks for it."""
    skill = (TOOLS / "skills" / "template-update" / "SKILL.md").read_text()
    step = skill.split("**Look for workarounds the new version replaces.**")[1].split("\n\n")[0]
    for word in ("changelog", "docs/decisions/", "docs/next-steps.md", "[[checks.project]]", "PR body"):
        assert word in step, word
    assert "workarounds" in skill.split("## Done when")[1]
