import json
from pathlib import Path

import pandas as pd
import preflight as pf


class _Cfg:
    def __init__(self, insee="00000", name="Test", dept="00", years=(2021, 2022, 2023)):
        self.insee_code, self.name, self.departement, self.dvf_years = insee, name, dept, years


def test_alsace_moselle_dvf_is_fail_without_probing():
    calls = []
    probe = lambda url, timeout=30: calls.append(url) or 200  # would say "available"
    c = pf.check_dvf(_Cfg(insee="68224", name="Mulhouse", dept="68"), probe=probe)
    assert c["severity"] == pf.FAIL
    assert c["detail"]["structural"] == "alsace_moselle_dvf_exclusion"
    assert calls == [], "must not waste a network probe on a structurally-excluded dept"


def test_dvf_none_partial_full():
    cfg = _Cfg(dept="59", years=(2021, 2022, 2023))
    none = pf.check_dvf(cfg, probe=lambda u, timeout=30: 404)
    assert none["severity"] == pf.FAIL and none["detail"]["years_available"] == 0
    only_one = {True: 0}
    def partial(u, timeout=30):
        only_one[True] += 1
        return 200 if only_one[True] == 1 else 404
    p = pf.check_dvf(cfg, probe=partial)
    assert p["severity"] == pf.WARN and p["detail"]["years_available"] == 1
    full = pf.check_dvf(cfg, probe=lambda u, timeout=30: 206)  # ranged 206 counts
    assert full["severity"] == pf.OK and full["detail"]["years_available"] == 3


def test_analyze_run_flags_thin_income_and_checks_neutrality(tmp_path):
    # neutral revenue, land share ~50%, only 2 distinct incomes -> quintiles WARN
    df = pd.DataFrame({
        "property_category": ["Single Family Residential"] * 4,
        "tax_change_pct": [10.0, -10.0, 5.0, -5.0],
        "current_tax": [1000.0, 1000.0, 1000.0, 1000.0],
        "new_tax":     [1100.0, 900.0, 1050.0, 950.0],   # sums to 4000 == current
        "taxable_land_value":        [50.0, 50.0, 50.0, 50.0],
        "taxable_improvement_value": [50.0, 50.0, 50.0, 50.0],
        "median_income": [20000.0, 20000.0, 30000.0, 30000.0],
    })
    cfg = _Cfg(name="Test")
    (tmp_path / "test.csv").write_text(df.to_csv(index=False), encoding="utf-8")
    checks = {c["check"]: c for c in pf.analyze_run(cfg, out_dir=str(tmp_path))}
    assert checks["model_ran"]["severity"] == pf.OK
    assert checks["revenue_neutrality"]["severity"] == pf.OK      # exact neutrality
    assert checks["income_quintiles"]["severity"] == pf.WARN      # 2 distinct < 5
    assert checks["land_share_band"]["severity"] == pf.OK         # 50% in band


def test_analyze_run_warns_when_not_run(tmp_path):
    checks = pf.analyze_run(_Cfg(name="Ghost"), out_dir=str(tmp_path))
    assert len(checks) == 1 and checks[0]["check"] == "model_ran"
    assert checks[0]["severity"] == pf.WARN


def test_diagnose_commune_marks_unmodellable_on_source_fail():
    # Alsace-Moselle -> DVF FAIL in 'source' category -> modellable False
    probe = lambda url, timeout=30: 200
    r = pf.diagnose_commune("mulhouse", _Cfg(insee="68224", name="Mulhouse", dept="68"),
                            out_dir="/nonexistent", probe=probe, rei_fetch=None)
    assert r["modellable"] is False
    assert r["verdict"] == pf.FAIL
    assert r["n_fail"] >= 1


def test_rei_layers_flags_material_excluded_share():
    cfg = _Cfg(insee="69029", name="Bron", dept="69")
    ok = pf.check_rei_layers(cfg, fetch=lambda c: {
        "2025": {"Commune": 95.0, "GFP": 3.0, "Syndicat": 2.0}})
    assert ok["severity"] == pf.OK
    assert ok["detail"]["excluded"] == {"Syndicat": 2}
    warn = pf.check_rei_layers(cfg, fetch=lambda c: {
        "2024": {"Commune": 1.0}, "2025": {"Commune": 80.0, "TSE": 20.0}})
    assert warn["severity"] == pf.WARN and warn["detail"]["year"] == "2025"
    assert warn["detail"]["excluded_share_pct"] == 20.0


def test_rei_layers_missing_is_fail_and_network_is_warn():
    cfg = _Cfg(insee="75101", name="Paris 1er", dept="75")
    assert pf.check_rei_layers(cfg, fetch=lambda c: {})["severity"] == pf.FAIL

    def boom(c):
        raise OSError("offline")
    assert pf.check_rei_layers(cfg, fetch=boom)["severity"] == pf.WARN


def test_dvf_year_requires_every_arrondissement():
    cfg = _Cfg(dept="75", years=(2024, 2025))
    cfg.sub_codes = ("75101", "75102")
    cfg.data_codes = ("75101", "75102")
    # 2025 missing for one arrondissement only -> that year does not count
    probe = lambda url, timeout=30: 404 if ("2025" in url and "75102" in url) else 206
    r = pf.check_dvf(cfg, probe=probe)
    assert r["severity"] == pf.WARN and r["detail"]["years"] == [2024]


def test_land_share_clip_warns_when_split_is_set_by_the_bound(tmp_path):
    import pandas as pd
    n = 10
    pinned = pd.DataFrame({
        "current_tax": [100.0] * n, "new_tax": [100.0] * n,
        "taxable_land_value": [85.0] * 8 + [50.0, 0.0],
        "taxable_improvement_value": [15.0] * 8 + [50.0, 0.0],
        "median_income": [None] * n,
    })
    pinned.to_csv(tmp_path / "test.csv", index=False)
    checks = {c["check"]: c for c in pf.analyze_run(_Cfg(name="Test"), out_dir=str(tmp_path))}
    clip = checks["land_share_clip"]
    assert clip["severity"] == pf.WARN
    assert clip["detail"]["at_cap_pct"] == round(100 * 8 / 9, 1)  # vacant row excluded


def test_land_share_clip_counts_the_residual_under_site_value(tmp_path):
    """Site-value shares may pass the bound; the sidecar's residual flag counts."""
    import pandas as pd
    n = 10
    shares = pd.DataFrame({
        "current_tax": [100.0] * n, "new_tax": [100.0] * n,
        "taxable_land_value": [95.0] * 9 + [0.0],          # every share above 85 %
        "taxable_improvement_value": [5.0] * 9 + [0.0],
        "median_income": [None] * n,
    })
    shares.to_csv(tmp_path / "test.csv", index=False)
    pd.DataFrame({"new_tax": [100.0] * n,
                  "residual_at_cap": [True] + [False] * (n - 1)}).to_csv(
        tmp_path / "test.households.csv", index=False)
    clip = {c["check"]: c for c in pf.analyze_run(_Cfg(name="Test"),
                                                   out_dir=str(tmp_path))}["land_share_clip"]
    assert clip["severity"] == pf.OK
    assert clip["detail"] == {"at_cap_pct": round(100 / 9, 1), "at_floor_pct": None}
    # a malformed flag column is not trusted: back to the share-based count
    pd.DataFrame({"new_tax": [100.0] * n,
                  "residual_at_cap": ["False", ""] + ["False"] * (n - 2)}).to_csv(
        tmp_path / "test.households.csv", index=False)
    clip = {c["check"]: c for c in pf.analyze_run(_Cfg(name="Test"),
                                                   out_dir=str(tmp_path))}["land_share_clip"]
    assert clip["detail"]["at_floor_pct"] is not None and clip["detail"]["at_cap_pct"] == 100.0


def test_probe_retries_transient_failures_but_not_404(monkeypatch):
    import urllib.error
    monkeypatch.setattr(pf.time, "sleep", lambda s: None)
    seq = []

    class Resp:
        status = 206
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def flaky(req, timeout=30):
        seq.append(1)
        if len(seq) < 3:
            raise TimeoutError("dropped")
        return Resp()
    monkeypatch.setattr(pf.urllib.request, "urlopen", flaky)
    assert pf._probe("https://example.org/f") == 206 and len(seq) == 3

    seq.clear()
    def missing(req, timeout=30):
        seq.append(1)
        raise urllib.error.HTTPError("u", 404, "nf", {}, None)
    monkeypatch.setattr(pf.urllib.request, "urlopen", missing)
    assert pf._probe("https://example.org/f") == 404 and len(seq) == 1

    seq.clear()
    def busy(req, timeout=30):
        seq.append(1)
        if len(seq) < 2:
            raise urllib.error.HTTPError("u", 503, "busy", {}, None)
        return Resp()
    monkeypatch.setattr(pf.urllib.request, "urlopen", busy)
    assert pf._probe("https://example.org/f") == 206 and len(seq) == 2

    seq.clear()
    def down(req, timeout=30):
        seq.append(1)
        raise OSError("offline")
    monkeypatch.setattr(pf.urllib.request, "urlopen", down)
    assert pf._probe("https://example.org/f") is None and len(seq) == 3


def test_rei_fetch_paginates_past_one_page(monkeypatch):
    import json
    import ingest
    rows = [{"annee": "2025", "destinataire": f"S{i}", "varlib": "MONTANT REEL",
             "valeur": 1.0} for i in range(150)]
    offsets = []

    def fake_get(url, *a, **k):
        off = int(url.split("offset=")[1].split("&")[0])
        offsets.append(off)
        return json.dumps({"results": rows[off:off + 100]}).encode()
    monkeypatch.setattr(ingest, "_get", fake_get)
    out = pf._rei_fb_by_layer(_Cfg(insee="75056"))
    assert offsets == [0, 100]
    assert len(out["2025"]) == 150


def _income_run(tmp_path, incomes, exempt, farmland):
    n = len(incomes)
    out = [e or f for e, f in zip(exempt, farmland)]
    df = pd.DataFrame({
        "property_category": ["Single Family Residential"] * n,
        "tax_change": [0.0] * n, "tax_change_pct": [0.0] * n,
        "current_tax": [0.0 if o else 100.0 for o in out],
        "new_tax": [0.0 if o else 100.0 for o in out],
        "taxable_land_value": [0.0 if o else 50.0 for o in out],
        "taxable_improvement_value": [0.0 if o else 50.0 for o in out],
        "median_income": incomes, "is_fully_exempt": exempt, "is_farmland_excluded": farmland,
    })
    (tmp_path / "test.csv").write_text(df.to_csv(index=False), encoding="utf-8")
    return {c["check"]: c for c in pf.analyze_run(_Cfg(), out_dir=str(tmp_path))}


def test_parcel_counts_and_incomes_follow_the_published_filter(tmp_path):
    # 10 published parcels with 10 incomes make 5 groups; 40 exempt parcels sharing one
    # income and 1 excluded farmland would break the groups if they were counted
    incomes = [20000.0 + 1000 * i for i in range(10)] + [20000.0] * 40 + [90000.0]
    checks = _income_run(tmp_path, incomes, [False] * 10 + [True] * 40 + [False],
                         [False] * 50 + [True])
    assert checks["model_ran"]["detail"] == {"parcels_processed": 51, "parcels_published": 10}
    assert checks["income_quintiles"]["detail"] == {"quintile_bins": 5, "distinct_incomes": 10}


def test_income_message_gives_the_real_cause(tmp_path):
    def message(incomes):
        n = len(incomes)
        return _income_run(tmp_path, incomes, [False] * n, [False] * n)["income_quintiles"]["message"]
    spread = [20000.0 + 1000 * i for i in range(10)]
    assert "partagent le même revenu" in message(spread + [20000.0] * 40)   # tied, not too few
    assert "trop peu varié" in message(spread[:4])
    assert "aucun revenu publié" in message([float("nan")] * 4)


def test_register_matches_the_published_figures():
    """The register must be regenerated whenever published results change (offline).

    It had kept 12 communes of an older version while the site published 221."""
    data = Path(__file__).resolve().parent / "site" / "public" / "data"
    read = lambda name: json.loads((data / name).read_text(encoding="utf-8"))
    reg = read("ingestion_register.json")
    rows = {r["commune_key"]: {c["check"]: c["detail"] for c in r["checks"]}
            for r in reg["communes"] + [m for ms in reg["territory_members"].values() for m in ms]}
    published, charted, at_cap = {}, {}, {}
    for c in read("index.json")["communes"]:
        page = read(f"{c['commune_key']}.json")
        if c["kind"] == "territory":
            published.update({m["commune_key"]: m for m in page["members"]})
        else:
            published[c["commune_key"]] = page["headline"]
            charted[c["commune_key"]] = bool(page["by_income_quintile"])
            at_cap[c["commune_key"]] = page["headline"]["built_at_cap_pct"]
    missing = set(published) - set(rows)
    assert not missing, f"not in the register: {sorted(missing)}"
    assert set(rows) - set(published) == {"mulhouse"}     # not modellable, no page
    for key, chart in charted.items():
        assert (rows[key]["income_quintiles"]["quintile_bins"] == 5) == chart, key
        assert rows[key]["land_share_clip"]["at_cap_pct"] == at_cap[key], key
    for key, p in published.items():
        assert rows[key]["model_ran"]["parcels_published"] == p["parcels_modeled"], key
        assert rows[key]["land_share_band"]["land_share_pct"] == p["land_share_pct"], key
