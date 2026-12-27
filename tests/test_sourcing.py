import json
import subprocess

import pytest
from vibecad import config
from vibecad.sourcing import bom, library, mcp
from vibecad.sourcing.providers import DigiKey, Lcsc, Mouser, Octopart, SourcingError

BOM = "Refs,Value,Footprint,Qty,MPN\n\"R1,R2\",10k,0603,2,RC0603FR-0710KL\nU1,MCU,QFN,1,\nC1,1u,0402,1,GRM155\n"


def cfg(extra=""):
    return config.Config.model_validate(__import__("tomllib").loads(
        f'[project]\nname="x"\n[sourcing]\ndistributors=["lcsc","digikey"]\n{extra}'))


def test_link_only_distributors_have_no_provider():
    names = [p.name for p in bom.make_providers(["lcsc", "adafruit", "amazon", "mcmaster", "misumi"], env={})]
    assert names == ["lcsc"]
    assert {"mcmaster", "misumi"} <= config.LINK_ONLY
    assert config.LINK_ONLY <= config.DISTRIBUTORS


def project(tmp_path, text=BOM):
    (tmp_path / "src" / "electrical" / "generated").mkdir(parents=True)
    (tmp_path / "src" / "electrical" / "generated" / "bom.csv").write_text(text)
    return tmp_path


def fake_http(table):
    def http(method, url, headers, body):
        for key, resp in table.items():
            if key in url:
                if isinstance(resp, Exception):
                    raise resp
                return resp
        raise AssertionError(url)
    return http


LCSC = {"components": [
    {"lcsc": 25804, "mfr": "RC0603FR-0710KL", "stock": 5000, "price": "0.002", "is_basic": True},
    {"lcsc": 1, "mfr": "RC0603FR-0710KL-X", "stock": 9, "price": "1"},  # fuzzy hit, ignored
]}


def test_missing_mpn_is_warning_then_error(tmp_path):
    p = project(tmp_path)
    f = bom.check_mpns(p)
    assert len(f) == 1 and f[0].severity == "warning" and "U1" in f[0].message
    assert bom.check_mpns(p, strict=True)[0].severity == "error"
    assert bom.check_mpns(tmp_path / "none") == []


def test_lcsc_exact_match_and_basic_note():
    o = Lcsc(fake_http({"components/list.json": LCSC}), env={}).lookup("RC0603FR-0710KL", 2)
    assert [(x.spn, x.stock, x.unit_price_usd) for x in o] == [("C25804", 5000, 0.002)]
    assert "basic" in o[0].note


def test_digikey_and_mouser_parse(monkeypatch):
    dk = {"/oauth2/token": {"access_token": "t"}, "search/keyword": {"Products": [
        {"ManufacturerProductNumber": "ABC", "QuantityAvailable": 120, "ProductStatus": {"Status": "Not For New Designs"},
         "ProductVariations": [{"DigiKeyProductNumber": "ABC-ND", "StandardPricing": [
             {"BreakQuantity": 1, "UnitPrice": 1.0}, {"BreakQuantity": 10, "UnitPrice": 0.5}]}]}]}}
    o = DigiKey(fake_http(dk), env={"DIGIKEY_CLIENT_ID": "a", "DIGIKEY_CLIENT_SECRET": "b"}).lookup("ABC", 20)[0]
    assert (o.spn, o.stock, o.unit_price_usd, o.lifecycle) == ("ABC-ND", 120, 0.5, "nrnd")
    mo = {"partnumber": {"SearchResults": {"Parts": [{"ManufacturerPartNumber": "abc", "MouserPartNumber": "1-ABC",
          "AvailabilityInStock": "1,234", "PriceBreaks": [{"Quantity": 1, "Price": "$0.99"}], "LifecycleStatus": ""}]}}}
    o = Mouser(fake_http(mo), env={"MOUSER_API_KEY": "k"}).lookup("ABC", 1)[0]
    assert (o.stock, o.unit_price_usd) == (1234, 0.99)


NEXAR = {"identity.nexar.com": {"access_token": "t"}, "graphql": {"data": {"supSearchMpn": {"results": [
    {"part": {"mpn": "ABC", "specs": [{"attribute": {"shortname": "lifecyclestatus"}, "displayValue": "Not Recommended for New Designs"}],
              "sellers": [{"company": {"name": "Digi-Key"}, "offers": [{"sku": "ABC-ND", "inventoryLevel": 500, "clickUrl": "https://x/dk",
                           "prices": [{"quantity": 1, "price": 1.0, "currency": "USD"}, {"quantity": 10, "price": 0.5, "currency": "USD"},
                                      {"quantity": 10, "price": 0.4, "currency": "EUR"}]}]},
                          {"company": {"name": "Avnet"}, "offers": [{"sku": "A-1", "inventoryLevel": 0, "prices": []}]}]}},
    {"part": {"mpn": "ABC-X", "sellers": [{"company": {"name": "Other"}, "offers": [{"sku": "Z", "inventoryLevel": 9, "prices": []}]}]}},
]}}}}


def test_octopart_parses_offers_per_seller():
    env = {"NEXAR_CLIENT_ID": "a", "NEXAR_CLIENT_SECRET": "b"}
    o = Octopart(fake_http(NEXAR), env=env).lookup("abc", 20)
    assert [(x.distributor, x.spn, x.stock, x.unit_price_usd, x.lifecycle) for x in o] == [
        ("octopart:Digi-Key", "ABC-ND", 500, 0.5, "nrnd"), ("octopart:Avnet", "A-1", 0, None, "nrnd")]  # fuzzy ABC-X and EUR ignored


def test_octopart_without_keys_is_skipped_not_failed():
    from vibecad.sourcing.providers import MissingCredentials
    with pytest.raises(MissingCredentials):
        Octopart(fake_http({}), env={}).lookup("ABC", 1)
    offers, findings = bom.search("ABC", 1, [Octopart(fake_http({}), env={})])
    assert offers == [] and "skipping octopart" in str(findings[0]) and findings[0].severity == "warning"


def test_octopart_errors_are_sourcing_errors():
    env = {"NEXAR_CLIENT_ID": "a", "NEXAR_CLIENT_SECRET": "b"}
    with pytest.raises(SourcingError, match="no access token"):
        Octopart(fake_http({"identity.nexar.com": {}}), env=env).lookup("ABC", 1)
    with pytest.raises(SourcingError, match="boom"):
        Octopart(fake_http({"identity.nexar.com": {"access_token": "t"}, "graphql": {"errors": [{"message": "boom"}]}}), env=env).lookup("ABC", 1)


def test_part_search_table_and_config():
    env = {"NEXAR_CLIENT_ID": "a", "NEXAR_CLIENT_SECRET": "b"}
    offers, findings = bom.search("ABC", 20, [Octopart(fake_http(NEXAR), env=env)])
    table = bom.search_table(offers, 20)
    assert findings == [] and "octopart:Digi-Key" in table and table.index("Digi-Key") < table.index("Avnet")  # priced first
    assert "octopart" in config.DISTRIBUTORS and "octopart" not in config.LINK_ONLY
    assert [p.name for p in bom.make_providers(["octopart"], env={})] == ["octopart"]


def test_refresh_flags(tmp_path):
    p = project(tmp_path)
    prov = [Lcsc(fake_http({"components/list.json": LCSC}), env={}), DigiKey(fake_http({}), env={})]
    f = bom.refresh(p, cfg('cost_target_usd = 0.001\n'), prov)
    msgs = [str(x) for x in f]
    assert any("skipping digikey" in m for m in msgs)  # no keys: warning, not failure
    assert any("GRM155" in m and "not found" in m and m.startswith("[error]") for m in msgs)
    assert any("exceeds" in m for m in msgs)
    assert not any("RC0603" in m and m.startswith("[error]") for m in msgs)
    data = json.loads((p / "build/sourcing/bom-status.json").read_text())
    assert data["lines"][0]["need"] == 2 and (p / "build/sourcing/bom-status.md").exists()


def test_refresh_stock_short_and_network_error(tmp_path):
    p = project(tmp_path, "Refs,Value,Footprint,Qty,MPN\nR1,10k,0603,1,RC0603FR-0710KL\n")
    f = bom.refresh(p, cfg('build_quantity = 10000\n'), [Lcsc(fake_http({"components": LCSC}), env={})])
    assert "best stock is 5000" in str(f[0]) and f[0].severity == "error"
    err = SourcingError("boom")
    f = bom.refresh(p, cfg(), [Lcsc(fake_http({"components": err}), env={})])
    assert [x.severity for x in f] == ["warning"]  # an errored lookup is not "not found"


def test_config_validation():
    with pytest.raises(Exception):
        cfg('mcp = ["nope"]\n')
    assert cfg().sourcing.mcp == ["pcbparts"]


def test_mcp_render_and_template_file(tmp_path):
    assert mcp.render(["pcbparts"])["mcpServers"]["pcbparts"]["url"].startswith("https://")
    cfgd = mcp.render(["partuno"])["mcpServers"]["partuno"]
    assert cfgd["env"]["MOUSER_API_KEY"] == "${MOUSER_API_KEY}"  # reference, never a value
    from conftest import ANSWER_SETS, render
    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "agent_harnesses": ["claude"]})
    assert json.loads((dst / ".mcp.json").read_text()) == mcp.render(["pcbparts"])
    import tomllib
    from vibecad.agents import files as agents
    toml = tomllib.loads(agents.codex_config(["pcbparts", "partuno"]))["mcp_servers"]
    assert toml["pcbparts"]["url"] == cfgd_url(mcp, "pcbparts")
    assert toml["partuno"]["env_vars"] == ["DIGIKEY_CLIENT_ID", "DIGIKEY_CLIENT_SECRET", "MOUSER_API_KEY"]  # names, never values


def test_gemini_mcp_servers(tmp_path):
    """Gemini CLI reads mcpServers from .gemini/settings.json: a streamable-HTTP server is `httpUrl` (its `url` is SSE), command servers
    are as in .mcp.json, secrets stay ${VAR} references."""
    from conftest import ANSWER_SETS, render
    from vibecad.agents import files as agents
    servers = agents.gemini_settings(["pcbparts", "partuno"])["mcpServers"]
    assert servers["pcbparts"] == {"httpUrl": mcp.render(["pcbparts"])["mcpServers"]["pcbparts"]["url"]}
    assert servers["partuno"] == mcp.render(["partuno"])["mcpServers"]["partuno"]
    assert servers["partuno"]["env"]["MOUSER_API_KEY"] == "${MOUSER_API_KEY}"
    dst = render(tmp_path / "p", {**ANSWER_SETS["defaults"], "agent_harnesses": ["gemini"]})
    written = json.loads((dst / ".gemini/settings.json").read_text())
    assert written["mcpServers"] == agents.gemini_servers(["pcbparts"])
    assert written["context"]["fileName"][0] == "AGENTS.md"
    assert "`.gemini/settings.json`" in (dst / "AGENTS.md").read_text()


def test_library_import(tmp_path):
    (tmp_path / "src" / "electrical").mkdir(parents=True)
    calls = []

    def runner(cmd):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    library.import_lcsc(tmp_path, "c2040", runner)
    library.import_lcsc(tmp_path, "C2040", runner)  # idempotent
    assert "--lcsc_id=C2040" in calls[0]
    fp = (tmp_path / "src/electrical/fp-lib-table").read_text()
    assert fp.count('(name "easyeda")') == 1 and "${KIPRJMOD}/lib/easyeda.pretty" in fp
    assert (tmp_path / "src/electrical/lib/parts.md").read_text().count("| C2040 |") == 1
    with pytest.raises(SystemExit):
        library.import_lcsc(tmp_path, "foo", runner)


def cfgd_url(m, name):
    return m.render([name])["mcpServers"][name]["url"]
