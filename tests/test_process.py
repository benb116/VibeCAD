"""How each part is made (`PROCESS` in the part file): which checks, fab packages and quotes it goes into."""
import json
import subprocess
import sys

import pytest
from conftest import ANSWER_SETS, overlay_example, render

from vibecad.checks import budget
from vibecad.fab import capabilities, profiles
from vibecad import config, mechanical

PIN = '''"""A turned aluminium pin."""
from build123d import Cylinder

PROCESS = "cnc-turned"
MATERIAL = "aluminum-6061"


def build():
    return Cylinder(radius=3, height=20)
'''


def sh(cwd, *args):
    return subprocess.run([sys.executable, "./vibecad", *args], cwd=cwd, capture_output=True, text=True)


def add_part(root, name="pin", text=PIN):
    (root / "src/mechanical/parts" / f"{name}.py").write_text(text)


@pytest.fixture()
def proj(tmp_path):
    dst = render(tmp_path / "p", ANSWER_SETS["defaults"])
    overlay_example(dst)
    return dst


def test_spec_is_read_without_running_the_part(tmp_path):
    f = tmp_path / "a.py"
    f.write_text('import nothing_installed\nPROCESS: str = "cnc-milled"\nMATERIAL = "brass"\nFINISH = "bead blast"\n')
    assert mechanical.read_spec(f) == mechanical.Spec("cnc-milled", "brass", "bead blast")
    f.write_text("def build():\n    PROCESS = 'cnc-milled'\n")
    assert mechanical.read_spec(f).process == "print"  # only a module-level value counts


@pytest.mark.parametrize("text,severity,message", [
    ('PROCESS = "cnc_milled"\n', "error", "PROCESS must be one of"),
    ('PROCESS = "cnc-" + "milled"\n', "error", "PROCESS must be one of"),
    ('PROCESS = "cnc-milled"\n', "error", "needs MATERIAL"),
    ('PROCESS = "cnc-milled"\nMATERIAL = "unobtainium"\n', "warning", "unknown material"),
])
def test_bad_specs_are_findings(proj, text, severity, message):
    add_part(proj, "bad", f'"""Note."""\n{text}def build():\n    pass\n')
    found = [f for f in mechanical.check_features(proj) if message in f.message]
    assert [f.severity for f in found] == [severity]


def test_a_machined_part_stays_out_of_the_print_checks_and_package(proj):
    add_part(proj)
    add_part(proj, "bar", PIN.replace("height=20", "height=900"))  # longer than any printer: not the print check's business
    r = sh(proj, "mechanical")
    assert r.returncode == 0, r.stdout + r.stderr
    r = sh(proj, "check", "printability")
    assert r.returncode == 0 and "pin" not in r.stdout and "bar" not in r.stdout, r.stdout
    r = sh(proj, "quote", "--for", "home-fdm")
    assert r.returncode == 0, r.stdout + r.stderr
    files = json.loads((proj / "build/fab/home-fdm/MANIFEST.json").read_text())["files"]
    assert any(f.startswith("parts/lid") for f in files) and not any("pin" in f or "bar" in f for f in files)
    order = json.loads((proj / "build/quote/home-fdm/quote.json").read_text())
    assert [p["part"] for p in order["raw"]["parts"]] == ["base", "lid"]


def test_no_printed_parts_means_no_print_package_or_check(proj):
    for f in (proj / "src/mechanical/parts").glob("*.py"):
        f.unlink()
    for d in ("assemblies", "checks"):
        for f in (proj / "src/mechanical" / d).glob("*"):
            f.unlink()
    add_part(proj)
    cfg = config.load(proj)
    assert "home-fdm" in profiles.defaults(cfg) and "home-fdm" not in profiles.defaults(cfg, proj)
    r = sh(proj, "fab", "--for", "home-fdm")
    assert "skipped, no part is printed" in r.stdout and not (proj / "build/fab/home-fdm").exists()
    assert "unverified" not in sh(proj, "check", "printability").stdout


def test_mass_budget_takes_the_material_from_the_part(proj):
    add_part(proj)
    b = budget.mass(proj, {"mass": {"part": [{"part": "pin"}]}}, volumes={"pin": 1000.0})
    assert b.total == pytest.approx(2.70)


def set_service(root, name="jlccnc"):
    f = root / "project.toml"
    text = f.read_text()
    assert "[sourcing]\n" in text
    f.write_text(text.replace("[sourcing]\n", f'[sourcing]\nmachining_service = "{name}"\n'))


def test_machined_parts_are_packaged_and_quoted_for_the_shop(proj):
    add_part(proj)
    r = sh(proj, "fab")
    assert "set [sourcing] machining_service" in r.stdout + r.stderr
    set_service(proj)
    assert "jlccnc" in profiles.defaults(config.load(proj), proj)
    r = sh(proj, "quote", "--for", "jlccnc")
    assert r.returncode == 0, r.stdout + r.stderr
    package = proj / "build/fab/jlccnc"
    assert sorted(f.name for f in (package / "parts").iterdir()) == ["pin.step"]
    assert (package / "parts.csv").read_text().splitlines() == ["Part,Process,Material,Finish", "pin,cnc-turned,aluminum-6061,"]
    order = json.loads((proj / "build/quote/jlccnc/quote.json").read_text())
    assert [(p["part"], p["material"]) for p in order["raw"]["parts"]] == [("pin", "aluminum-6061")]
    assert order["indicative_total_usd"] is None
    assert any("no threads" in item for item in order["checklist"])


def test_a_machine_shop_is_not_in_the_defaults_without_machined_parts(proj):
    set_service(proj)
    assert "jlccnc" not in profiles.defaults(config.load(proj), proj)
    assert "no part is machined" in sh(proj, "fab", "--for", "jlccnc").stdout


def test_machining_limits_can_be_overridden(proj):
    set_service(proj)
    f = proj / "project.toml"
    f.write_text(f.read_text() + "\n[sourcing.machining_limits]\nmin_wall_mm = 0.6\n")
    _, limits = capabilities.machining(config.load(proj))
    assert limits["cnc-milled"].min_wall_mm == 0.6 and limits["cnc-turned"].min_hole_mm == 1.0
