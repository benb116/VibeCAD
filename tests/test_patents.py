"""Patent reports (`./vibecad patents`): judgements flow from elements to claims to the result, a person's changes win and
are kept apart, and the check catches skipped claim language and evidence that changed since the report's commit."""
import json
import re
import subprocess
import sys
import threading
import tomllib
import urllib.error
import urllib.request

import pytest
from conftest import ANSWER_SETS, TOOLS, git_init, launch_chromium, render
from vibecad.records import patents

CLAIMS = """What is claimed is:
1. A top comprising: (a) a body having
12. lights on it; and (b) a sensor in the body.
2. The top of claim 1, wherein the sensor is a magnetometer.
3. The top of claim 2, further comprising a radio.
4. A method of spinning a top, comprising lighting a lamp.
5. The top of claim 1, further comprising a whistle.
"""
REPORT = """
[patent]
title = "A <b>top</b>"
status = "in force"
status_source = "USPTO"
status_checked = "2027-01-01"

[design]
configuration = "default build"

[[claim]]
number = 1
[[claim.element]]
id = "1a"
claim = "A top comprising ... a body having 12. lights on it"
design = "Twelve lights"
match = "met"
evidence = ["R1", "src/system.toml"]
[[claim.element]]
id = "1b"
claim = "a **sensor** in the body"
short = "a sensor"
design = "None"
match = "not met"

[[claim]]
number = 2
adds = "A magnetometer"
design = "None"
match = "unclear"
question = "What counts?"

[[claim]]
number = 4
[[claim.element]]
id = "4a"
claim = "A method of spinning a top, comprising lighting a lamp"
short = "a lamp"
design = "No lamp"
match = "not met"

[[change]]
kind = "closer"
change = "Add a sensor"
sets = {"1b" = "met"}

[text]
claims = '''
""" + CLAIMS + "'''\n"


@pytest.fixture
def project(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["no-firmware"])
    req = dst / "docs" / "requirements.md"
    rows = [ln for ln in req.read_text().splitlines() if not re.match(r"\|\s*R1\s*\|", ln)]   # the template's stub
    req.write_text("\n".join([*rows, "", "| ID | Requirement | Verified by |", "| --- | --- | --- |", "| R1 | Twelve lights | manual |", ""]))
    git_init(dst)
    f = dst / "docs" / "patents" / "US1234567B2.toml"
    f.parent.mkdir()
    f.write_text(REPORT)
    patents.stamp(dst, f)
    patents.write_index(dst)
    return dst


def report(root):
    return patents.load(root / "docs" / "patents" / "US1234567B2.toml")


def messages(root):
    return [f"{f.severity}: {f.message}" for f in patents.lint(root)]


def test_claims_are_split_by_running_number_and_linked_to_their_parents(project):
    rep = report(project)
    assert list(rep.claims) == [1, 2, 3, 4, 5]
    assert "12. lights on it" in rep.claims[1]   # a number that does not continue the count is part of the claim
    assert rep.parents == {1: [], 2: [1], 3: [2], 4: [], 5: [1]}
    assert patents.find_parents(4, "The top of any of claims 1 to 3") is None


def test_a_changed_judgement_flows_downstream(project):
    rep = report(project)
    assert [rep.whole(n) for n in rep.claims] == ["not met"] * 5 and rep.result() == "not met"
    assert rep.own(2) == "unclear"
    patents.save_review(rep, [{"id": "1b", "match": "met", "note": 'why "so" \\ now\n'}])
    rep = report(project)
    assert (rep.whole(1), rep.whole(2), rep.whole(3), rep.whole(4)) == ("met", "unclear", "not checked", "not met")
    assert rep.result() == "met" and rep.review["1b"]["note"] == 'why "so" \\ now' and rep.review["1b"]["was"] == "not met"
    patents.write_index(project)
    assert "**Matches as read** (claim 1)" in (project / "docs/patents/README.md").read_text()
    assert any("claim 3 is not checked" in m for m in messages(project))   # it was ruled out before
    patents.save_review(rep, [{"id": "1b", "match": "not met"}])   # back to the report's own: nothing left to keep
    assert not patents.review_file(rep).exists()


def test_a_claim_that_depends_on_several_takes_the_best_parent(project):
    f = project / "docs/patents/US1234567B2.toml"
    f.write_text(f.read_text().replace("The top of claim 1, further comprising a whistle", "The top of claim 1 or 4, further comprising a whistle"))
    with pytest.raises(patents.PatentError, match="claim 5 names more than one"):
        report(project)
    f.write_text(f.read_text() + '\n[[claim]]\nnumber = 5\ndepends_on = [1, 4]\nadds = "A whistle"\ndesign = "One"\nmatch = "met"\n')
    rep = report(project)
    rep.review = {"4a": {"id": "4a", "match": "met", "was": "not met"}}
    assert rep.whole(1) == "not met" and rep.whole(5) == "met"


def test_check_passes_and_catches_skipped_language_and_invented_quotes(project):
    assert messages(project) == []
    f = project / "docs/patents/US1234567B2.toml"
    f.write_text(f.read_text().replace('claim = "a **sensor** in the body"', 'claim = "a gyroscope"'))
    out = "\n".join(messages(project))
    assert 'no element covers "and b a sensor in the body"' in out and '"a gyroscope" is not in the claim text' in out


def test_check_names_the_elements_whose_evidence_changed(project):
    f = project / "src/system.toml"
    f.write_text(f.read_text() + "\n# changed\n")
    req = project / "docs/requirements.md"
    req.write_text(req.read_text() + "\nA new paragraph that leaves R1 alone.\n")
    out = messages(project)
    assert len(out) == 1 and out[0].startswith("warning") and "src/system.toml changed since" in out[0] and "re-check 1a" in out[0]
    req.write_text(req.read_text().replace("Twelve lights", "Ten lights"))
    assert any("R1 changed since" in m for m in messages(project))


def test_check_warns_when_the_report_moved_under_a_hand_made_judgement(project):
    patents.save_review(report(project), [{"id": "1b", "match": "met"}])
    f = project / "docs/patents/US1234567B2.toml"
    f.write_text(f.read_text().replace('design = "None"\nmatch = "not met"', 'design = "None"\nmatch = "unclear"\nquestion = "q"'))
    patents.write_index(project)
    assert any('1b: changed by hand from "not met", but the report now says "unclear"' in m for m in messages(project))


def test_stamp_keeps_the_rest_of_the_report_and_marks_uncommitted_work(project):
    f = project / "docs/patents/US1234567B2.toml"
    d = tomllib.loads(f.read_text())["design"]
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=project, capture_output=True, text=True).stdout
    assert head.startswith(d["commit"]) and d["configuration"] == "default build" and "uncommitted" not in d
    (project / "src/system.toml").open("a").write("\n# wip\n")
    before = f.read_text().split("[[claim]]", 1)[1]
    patents.stamp(project, f)
    patents.stamp(project, f)
    assert tomllib.loads(f.read_text())["design"]["uncommitted"] is True
    assert f.read_text().split("[[claim]]", 1)[1] == before and f.read_text().count("commit = ") == 1


def test_the_page_data_cannot_close_its_script(project):
    f = project / "docs/patents/US1234567B2.toml"
    f.write_text(f.read_text().replace("A <b>top</b>", "</script><script>alert(1)</script>"))
    page = patents.export(project, "US1234567B2").read_text()
    assert "<script>alert(1)" not in page and "@@" not in page
    assert json.loads(page.split('id="data">')[1].split("</script>")[0])["patent"]["title"].startswith("</script>")


def test_cli_starts_a_report_and_lists_the_check(project):
    def sh(*a):
        return subprocess.run([sys.executable, "./vibecad", *a], cwd=project, capture_output=True, text=True)
    r = sh("patents", "--new", "EP1000000A1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert sh("patents").returncode == 1   # the claims are not pasted yet
    assert sh("patents", "--new", "../x").returncode == 1 and sh("patents", "--new", "EP1000000A1").returncode == 1
    for f in (project / "docs/patents").glob("EP*"):
        f.unlink()
    assert sh("patents").returncode == 0 and sh("check", "patents").returncode == 0


def test_the_sample_report_in_the_skill_is_valid(project):
    f = project / "docs/patents/US0000000B2.toml"
    f.write_text((TOOLS / "skills/patent-review/references/report.toml").read_text())
    found = [x.message for x in patents.lint_report(project, patents.load(f))]
    assert all("evidence" in m for m in found), found   # it cites an invented project


def test_a_new_project_has_no_patents_folder_until_the_first_report(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["no-firmware"])
    git_init(dst)
    for cmd in (["patents"], ["check", "patents"], ["patents", "--view"]):
        subprocess.run([sys.executable, "./vibecad", *cmd], cwd=dst, capture_output=True, timeout=60)
        assert not (dst / "docs/patents").exists(), cmd
    f = patents.new(dst, "US1234567B2")
    assert [p.name for p in f.parent.iterdir()] == ["US1234567B2.toml"]   # one file per patent


@pytest.fixture
def viewer(project):
    srv = patents.viewer(project, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def post(url, body, **headers):
    req = urllib.request.Request(url, json.dumps(body).encode(), headers, method="POST")
    try:
        return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req).status
    except urllib.error.HTTPError as ex:
        return ex.code


def test_the_viewer_saves_only_for_its_own_page(project, viewer):
    page = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(viewer + "/US1234567B2.html").read().decode()
    token = page.split("TOKEN = '")[1].split("'")[0]
    url, rows = viewer + "/US1234567B2.html", [{"id": "1b", "match": "met"}]
    assert post(url, rows) == 403 and post(url, rows, **{"X-Vibecad": "guess"}) == 403
    assert post(url, rows, **{"X-Vibecad": token, "Host": "evil.example"}) == 403
    assert post(url, [{"id": "1b", "match": "maybe"}], **{"X-Vibecad": token}) == 400
    assert not (project / "docs/patents/US1234567B2.review.toml").exists()
    assert post(url, rows, **{"X-Vibecad": token}) == 200
    assert report(project).result() == "met"
    assert token not in patents.export(project, "US1234567B2").read_text()   # an exported page cannot save
    assert sorted(p.name for p in (project / "docs/patents").iterdir()) == ["README.md", "US1234567B2.review.toml", "US1234567B2.toml"]


def test_page_and_tool_agree_and_changes_are_saved(project, viewer):
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        b = launch_chromium(p)
        page = b.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(viewer + "/US1234567B2.html")

        def shown():
            return [page.text_content(f"[data-{'own' if not ps else 'whole'}='{n}']").split(" ", 1)[1] for n, ps in report(project).parents.items()]

        assert page.text_content("#result") == "No claim matches Widget as read"
        assert shown() == [report(project).whole(n) for n in report(project).claims]
        assert page.text_content("[data-set='0']").count("met") == 2 and "Claim 1 would be\u25cf met" in page.text_content("[data-set='0']")
        page.select_option("[id='j-1b']", "met")
        assert page.text_content("#result") == "Claim 1 matches Widget as read"
        page.fill("[id='w-1b']", "because")
        page.click("#keep")
        page.wait_for_function("document.getElementById('save').hidden")
        rep = report(project)
        assert shown() == [rep.whole(n) for n in rep.claims] and rep.review["1b"]["note"] == "because"
        page.reload()
        assert page.input_value("[id='j-1b']") == "met"
        # exported as a plain file there is nothing to save to: changes are copied instead
        page.goto(patents.export(project, "US1234567B2").as_uri())
        page.select_option("[id='j-4a']", "unclear")
        assert page.text_content("#keep") == "Copy changes"
        b.close()
    assert not errors
