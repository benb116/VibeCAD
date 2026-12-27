"""`./vibecad quote`: order details, scaled distributor BOMs, indicative prices and checklists (a stand-in kicad-cli, as in test_fab)."""
import csv
import json
import subprocess
import sys

import pytest
from test_fab import proj  # noqa: F401  (fixture: example project with a stub kicad-cli)

from vibecad.fab import capabilities, quote


def run(p, *args):
    return subprocess.run([sys.executable, "./vibecad", "quote", *args], cwd=p, capture_output=True, text=True)


def test_pricing_data_present_for_every_vendor():
    for n in capabilities.names():
        c = capabilities.load(n)
        assert all(k.price_per_cm2_usd for k in c.classes) and all(p.price_per_cm3_usd is not None for p in c.process), n
    assert capabilities.load("jlcpcb").assembly is not None


def test_board_quote(proj):
    r = run(proj, "--for", "jlcpcb", "--qty", "3")
    assert r.returncode == 0, r.stdout + r.stderr
    o = json.loads((proj / "build/quote/jlcpcb/quote.json").read_text())
    raw = o["raw"]
    assert raw["layers"] == 2 and raw["quantity_wanted"] == 3 and raw["quantity_to_order"] == 5  # JLCPCB sells 5 at least
    assert raw["board_usd"] >= 2 and o["indicative_total_usd"] == raw["board_usd"]
    md = (proj / "build/quote/jlcpcb/QUOTE.md").read_text()
    assert "Surface finish" in md and "Upload checklist" in md and "gerbers.zip" in md
    assert (proj / "build/quote/README.md").is_file()


def test_assembly_quote_counts_placements(proj):
    assert run(proj, "--for", "jlcpcb-pcba").returncode == 0
    a = json.loads((proj / "build/quote/jlcpcb-pcba/quote.json").read_text())["raw"]["assembly"]
    assert a["placements_per_board"] == 2 and a["unique_parts"] == 1 and a["sides"] == ["Bottom", "Top"]
    assert a["assembly_usd"] == pytest.approx(8 + 1.5 + 3 + 0.002 * 2 * 5)


def test_distributor_bom_is_scaled_and_spares(proj):
    t = proj / "project.toml"
    t.write_text(t.read_text().replace("[quote]\n", "[quote]\nspares_pct = 10\n", 1))
    assert run(proj, "--for", "digikey-bom", "--qty", "10").returncode == 0
    f = proj / "build/quote/digikey-bom/bom-x10.csv"
    rows = list(csv.DictReader(f.open()))
    base = list(csv.DictReader((proj / "build/fab/digikey-bom/bom.csv").open()))
    assert [int(r["Quantity"]) for r in rows] == [int(-(-int(b["Quantity"]) * 11 // 1)) for b in base]
    assert list(rows[0]) == list(base[0])  # the distributor's own columns


def test_parts_estimate_from_bom_status():
    st = {"builds": 1, "lines": [
        {"need": 2, "offers": [{"distributor": "DigiKey", "stock": 100, "unit_price_usd": 0.5}, {"distributor": "Mouser", "stock": 100, "unit_price_usd": 0.4}]},
        {"need": 1, "offers": [{"distributor": "DigiKey", "stock": 0, "unit_price_usd": 1.0}]}]}
    assert quote.parts_estimate(st, 10, "digikey") == (10.0, 1, 2)
    assert quote.parts_estimate(st, 10) == (8.0, 1, 2)
    assert quote.parts_estimate(None, 1) == (None, 0, 0)


def test_reuse_only_when_committed(proj):
    from conftest import git_init
    git_init(proj)
    assert "building" in run(proj, "--for", "home-fdm").stdout
    assert "reusing" in run(proj, "--for", "home-fdm").stdout
    assert "building" in run(proj, "--for", "home-fdm", "--rebuild").stdout


def test_print_quote_has_volumes(proj):
    r = run(proj, "--for", "home-fdm")
    assert r.returncode == 0, r.stdout + r.stderr
    o = json.loads((proj / "build/quote/home-fdm/quote.json").read_text())
    assert o["raw"]["parts"] and o["indicative_total_usd"] > 0


def test_unknown_profile(proj):
    r = run(proj, "--for", "nope")
    assert r.returncode != 0


def test_octopart_profile_is_a_bom_package():
    from vibecad.fab import profiles
    p = profiles.load("octopart-bom")
    assert p.kind == "bom" and [c.header for c in p.steps[0].columns][:3] == ["MPN", "Manufacturer", "Quantity"]
