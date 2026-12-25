import json
import numpy as np
import pandas as pd
import pytest
import export_web as ew


def _toy_df():
    return pd.DataFrame({
        "property_category": ["Single Family Residential", "Vacant Land",
                               "Commercial", "Condominium"],
        "current_tax": [1000.0, 50.0, 2000.0, 800.0],
        "new_tax":     [900.0, 400.0, 1900.0, 850.0],
        "tax_change":  [-100.0, 350.0, -100.0, 50.0],
        "tax_change_pct": [-10.0, 700.0, -5.0, 6.25],
        "taxable_land_value":        [50000.0, 80000.0, 120000.0, 40000.0],
        "taxable_improvement_value": [150000.0, 0.0, 180000.0, 110000.0],
        "is_fully_exempt": [False, False, False, False],
        "median_income": [22000.0, 22000.0, 35000.0, 35000.0],
    })


def test_build_headline_basic():
    h = ew.build_headline(_toy_df())
    assert h["parcels_modeled"] == 4
    assert h["land_base_eur"] == 290000.0
    assert h["improvement_base_eur"] == 440000.0
    assert h["tax_base_eur"] == 730000.0
    assert h["neutral_levy_eur"] == 4050.0          # Σ new_tax
    assert h["gross_shifted_eur"] == 600.0          # Σ|Δ|
    assert h["net_shifted_eur"] == 400.0            # Σ Δ>0
    assert h["land_share_pct"] == 39.7
    assert h["gross_pct_of_levy"] == 14.8
    assert h["currency"] == "EUR"


def test_build_buckets_partition_and_sum():
    # each toy parcel 11 times, so no group falls under MIN_GROUP_PARCELS
    buckets = ew.build_buckets(pd.concat([_toy_df()] * 11, ignore_index=True))
    assert [b["bucket"] for b in buckets] == ["vacant", "lt10", "r10_25", "r25_50", "ge50"]
    assert sum(b["parcels"] for b in buckets) == 44
    # Vacant Land has 0 improvement -> its 11 copies in the vacant bucket
    assert next(b for b in buckets if b["bucket"] == "vacant")["parcels"] == 11
    assert abs(sum(b["value_pct_of_base"] or 0 for b in buckets) - 100.0) < 0.5


def test_by_category_win_lose_honest():
    toy = pd.concat([_toy_df()] * 11, ignore_index=True)
    cats = {c["category"]: c for c in ew.build_by_category(toy)}
    sfr = cats["Single Family Residential"]
    assert sfr["label_fr"] == "Maison individuelle"
    assert sfr["count_paying_more"] == 0          # −100 € → pays less
    assert sfr["share_paying_more_pct"] == 0.0
    vac = cats["Vacant Land"]
    assert vac["count_paying_more"] == 11         # +350 € → pays more
    assert vac["share_paying_more_pct"] == 100.0


def test_income_quintile_none_when_no_income():
    df = _toy_df()
    df["median_income"] = np.nan
    assert ew.build_by_income_quintile(df) is None


def test_income_quintile_returns_bins_when_present():
    rng = np.random.default_rng(0)
    df = pd.DataFrame({
        "property_category": np.where(rng.random(200) < 0.7,
                                      "Single Family Residential", "Commercial"),
        "current_tax": rng.uniform(500, 2000, 200),
        "tax_change": rng.uniform(-200, 200, 200),
        "tax_change_pct": rng.uniform(-20, 20, 200),
        "median_income": rng.uniform(18000, 40000, 200),
    })
    q = ew.build_by_income_quintile(df)
    assert q is not None and len(q) == 5
    assert [r["quintile"] for r in q] == [1, 2, 3, 4, 5]
    assert all("median_change_pct_residential" in r for r in q)


def test_sensitivity_brackets_base_through_real_solver():
    from lvt.lvt_utils import model_split_rate_tax
    # _toy_df()'s new_tax/tax_change are hand-crafted for the pure-arithmetic
    # tests (Tasks 2-3). The sensitivity check needs a *solver-consistent*
    # frame, because in production new_tax IS the solver's output. So re-solve
    # the toy land/improvement values through the real solver and rebuild the
    # change columns before asserting. (Do NOT change _toy_df itself.)
    df = _toy_df()
    _lm, _im, _rev, solved = model_split_rate_tax(
        df=df.copy(), land_value_col="taxable_land_value",
        improvement_value_col="taxable_improvement_value",
        current_revenue=float(df["current_tax"].sum()), land_improvement_ratio=4.0)
    df["new_tax"] = solved["new_tax"].to_numpy(dtype=float)
    df["tax_change"] = df["new_tax"] - df["current_tax"]
    df["tax_change_pct"] = 100.0 * df["tax_change"] / df["current_tax"]

    s = ew.build_headline_sensitivity(df, ratio=4.0, delta_pt=10.0)
    assert set(s) == {"delta_pt", "base", "low", "high"}
    # land share ordering: low < base < high
    assert s["low"]["land_share_pct"] < s["base"]["land_share_pct"] < s["high"]["land_share_pct"]
    # re-solving at the base share reproduces the headline gross within rounding
    h = ew.build_headline(df)
    assert abs(s["base"]["gross_pct_of_levy"] - h["gross_pct_of_levy"]) < 1.0
    for leg in ("base", "low", "high"):
        assert "median_change_pct_residential" in s[leg]
        assert "share_paying_more_pct" in s[leg]


def test_resolve_at_land_share_rejects_degenerate_share():
    # all-land (s==1) or all-improvement (s==0) makes uniform tilting undefined;
    # the guard must raise rather than silently propagate NaN through the solver.
    df = _toy_df()
    df["taxable_improvement_value"] = 0.0   # s == 1
    with pytest.raises(ValueError):
        ew._resolve_at_land_share(df, 0.5, 4.0, float(df["current_tax"].sum()))


def test_aggregate_guard_rejects_per_parcel_and_forbidden_tokens():
    good = {
        "commune_key": "x", "insee": "1", "name": "X", "departement": "1",
        "reference_year": 2025, "model_type": "split_rate:4.0",
        "headline": {"currency": "EUR"}, "headline_sensitivity": {},
        "by_category": [], "by_income_quintile": None,
        "by_improvement_ratio": [], "provenance": {}, "currency": "EUR",
    }
    ew.assert_aggregate_only(good)                 # no raise

    with pytest.raises(AssertionError):
        bad = dict(good); bad["parcels_detail"] = [{"id": 1}]   # stray per-parcel array
        ew.assert_aggregate_only(bad)

    with pytest.raises(AssertionError):
        leak = dict(good); leak["provenance"] = {"note": "std_geoid leaked"}
        ew.assert_aggregate_only(leak)

    with pytest.raises(AssertionError):
        oversized = dict(good)
        oversized["by_category"] = [{"category": str(i)} for i in range(11)]  # 11 > 10
        ew.assert_aggregate_only(oversized)


def test_payload_assembles_for_toy(monkeypatch, tmp_path):
    # write a toy commune CSV and point load_parcels at it via a fake config
    import config
    df = _toy_df()
    (tmp_path / "x.csv").write_text(df.to_csv(index=False), encoding="utf-8")

    class _Cfg:
        insee_code, name, departement, reference_year, split_rate_ratio = \
            "00000", "X", "00", 2025, 4.0
        construction_cost_eur_m2 = 1900.0
        land_share_bounds = (0.15, 0.85)
    monkeypatch.setitem(config.COMMUNES, "x", _Cfg())

    payload = ew.build_commune_payload("x", out_dir=str(tmp_path))
    ew.assert_aggregate_only(payload)
    assert payload["headline"]["parcels_modeled"] == 4
    assert payload["by_income_quintile"] is None   # only 2 distinct incomes
    blob = json.dumps(payload, ensure_ascii=False)
    for bad in ("$", "_usd", "minority_pct", "black_pct", "std_geoid"):
        assert bad not in blob


def _solved_frame(n=400, seed=7):
    """A commune-like frame solved centrally with the real upstream solver."""
    from lvt.lvt_utils import model_split_rate_tax
    rng = np.random.default_rng(seed)
    cats = rng.choice(["Single Family Residential", "Condominium", "Commercial",
                       "Vacant Land"], n, p=[0.4, 0.35, 0.15, 0.1])
    land = rng.uniform(40_000, 300_000, n)
    imp = np.where(cats == "Vacant Land", 0.0, rng.uniform(50_000, 400_000, n))
    cur = np.where(cats == "Vacant Land", 0.0, rng.uniform(500, 3000, n))
    df = pd.DataFrame({
        "property_category": cats, "taxable_land_value": land,
        "taxable_improvement_value": imp, "current_tax": cur,
        "median_income": rng.choice([15e3, 17e3, 20e3, 22e3, 25e3, 27e3, 30e3, 35e3,
                                     40e3, 47e3, 55e3, 60e3], n),
    })
    _lm, _im, _rev, solved = model_split_rate_tax(
        df=df.copy(), land_value_col="taxable_land_value",
        improvement_value_col="taxable_improvement_value",
        current_revenue=float(cur.sum()), land_improvement_ratio=4.0)
    df["new_tax"] = solved["new_tax"].to_numpy(dtype=float)
    df["tax_change"] = df["new_tax"] - df["current_tax"]
    with np.errstate(divide="ignore", invalid="ignore"):
        df["tax_change_pct"] = 100.0 * df["tax_change"] / df["current_tax"]
    return df


def test_band_base_leg_reproduces_central_groups():
    df = _solved_frame()
    s = ew.build_headline_sensitivity(df, ratio=4.0)
    cat = {r["category"]: r for r in ew.build_by_category(df)}
    for r in s["base"]["by_category"]:
        c = cat[r["category"]]
        assert r["median_change_pct"] == c["median_change_pct"]
        assert r["share_paying_more_pct"] == c["share_paying_more_pct"]
        assert abs(r["median_change_eur"] - c["median_change_eur"]) <= 1
    q = ew.build_by_income_quintile(df)
    assert [r["median_change_pct_residential"] for r in s["base"]["by_income_quintile"]] \
        == [r["median_change_pct_residential"] for r in q]


def test_band_groups_move_with_land_share():
    df = _solved_frame()
    s = ew.build_headline_sensitivity(df, ratio=4.0)
    vac = {leg: next(r for r in s[leg]["by_category"] if r["category"] == "Vacant Land")
           for leg in ("low", "base", "high")}
    # more weight on land -> vacant land's median € change rises monotonically
    assert vac["low"]["median_change_eur"] <= vac["base"]["median_change_eur"] \
        <= vac["high"]["median_change_eur"]
    for leg in ("low", "high"):
        assert len(s[leg]["by_income_quintile"]) == 5
        assert set(s[leg]["by_category"][0]) == set(ew.BAND_CATEGORY_KEYS)


def test_guard_checks_nested_band_rows():
    df = _solved_frame()
    payload = {"commune_key": "x", "headline_sensitivity":
               ew.build_headline_sensitivity(df, ratio=4.0)}
    ew.assert_aggregate_only(payload)
    payload["headline_sensitivity"]["low"]["by_category"][0]["parcel_ids"] = ["x"]
    with pytest.raises(AssertionError):
        ew.assert_aggregate_only(payload)
    payload["headline_sensitivity"]["low"]["by_category"][0].pop("parcel_ids")
    payload["headline_sensitivity"]["low"]["by_category"][0]["category"] = ["a", "b"]
    with pytest.raises(AssertionError):
        ew.assert_aggregate_only(payload)
    payload["headline_sensitivity"]["low"]["by_category"][0]["category"] = "Condominium"
    payload["headline_sensitivity"]["extra"] = {}
    with pytest.raises(AssertionError):
        ew.assert_aggregate_only(payload)


def test_weighted_median():
    assert ew.weighted_median([1.0, 2.0, 3.0], [1, 1, 1]) == 2.0
    # one heavy value dominates: a 200-flat block outweighs three houses
    assert ew.weighted_median([5.0, 5.0, 5.0, -10.0], [1, 1, 1, 200]) == -10.0
    assert ew.weighted_median([np.nan, 4.0], [10, 1]) == 4.0
    assert ew.weighted_median([1.0], [0]) is None


def test_quintile_totals_and_households_tell_the_group_story():
    # each group: twelve houses at +10 %, nine 10-flat blocks at −20 % -> the
    # median parcel pays more, but the group and the typical household pay less
    # (each block under a tenth of the group's dwellings: MAX_DWELLING_SHARE)
    houses = dict(property_category="Single Family Residential", current_tax=1000.0,
                  tax_change=100.0, tax_change_pct=10.0, n_dwellings=1.0)
    block = dict(property_category="Large Multi-Family (5+ units)", current_tax=20000.0,
                 tax_change=-4000.0, tax_change_pct=-20.0, n_dwellings=10.0)
    shop = dict(property_category="Commercial", current_tax=5000.0,
                tax_change=-2500.0, tax_change_pct=-50.0, n_dwellings=0.0)
    rows = []
    for q in range(5):   # two IRIS incomes per group (MIN_IRIS_INCOMES)
        for i, r in enumerate([houses] * 12 + [block] * 9 + [shop]):
            rows.append({**r, "median_income": 20000.0 + 1000 * q + 500 * (i % 2)})
    q1 = ew.build_by_income_quintile(pd.DataFrame(rows))[0]
    assert q1["median_change_pct_residential"] == 10.0
    assert q1["total_change_pct"] == round(100 * (1200 - 36000) / 192000, 1)  # shop excluded
    assert q1["household_median_change_pct"] == -20.0
    assert q1["dwellings"] == 102
    # older runs without dwelling counts: household figure unset, not guessed
    q1 = ew.build_by_income_quintile(pd.DataFrame(rows).drop(columns="n_dwellings"))[0]
    assert q1["household_median_change_pct"] is None and q1["total_change_pct"] is not None


def test_category_euros_per_dwelling():
    # Lyon's case: a block's change per parcel dwarfs a house's, per flat it is small
    houses = dict(property_category="Single Family Residential", tax_change=267.0,
                  tax_change_pct=20.0, n_dwellings=1.0)
    blocks = [dict(property_category="Large Multi-Family (5+ units)",
                   tax_change=800.0 + 10 * i, tax_change_pct=9.6, n_dwellings=20.0)
              for i in range(12)]
    shop = dict(property_category="Commercial", tax_change=-200.0, tax_change_pct=-6.0,
                n_dwellings=0.0)
    df = pd.DataFrame([houses] * 12 + blocks + [shop] * 12)
    cats = {c["category"]: c for c in ew.build_by_category(df)}
    blk = cats["Large Multi-Family (5+ units)"]
    assert blk["median_change_eur"] > cats["Single Family Residential"]["median_change_eur"]
    assert blk["median_change_eur_per_dwelling"] == round(850.0 / 20, 0)   # 42 €
    assert blk["dwellings"] == 240
    assert blk["household_median_change_pct"] == 9.6
    assert blk["share_dwellings_paying_more_pct"] == 100.0
    assert cats["Single Family Residential"]["median_change_eur_per_dwelling"] == 267.0
    assert cats["Commercial"]["median_change_eur_per_dwelling"] is None
    assert cats["Commercial"]["dwellings"] is None
    assert cats["Commercial"]["share_dwellings_paying_more_pct"] is None
    # older runs without counts, a missing count, or one dominant block: unset
    old = {c["category"]: c for c in ew.build_by_category(df.drop(columns="n_dwellings"))}
    assert old["Large Multi-Family (5+ units)"]["median_change_eur_per_dwelling"] is None
    gap = df.copy()
    gap.loc[12, "n_dwellings"] = np.nan
    gap = {c["category"]: c for c in ew.build_by_category(gap)}
    assert gap["Large Multi-Family (5+ units)"]["dwellings"] is None
    dom = df.copy()
    dom.loc[12, "n_dwellings"] = 1000.0
    dom = {c["category"]: c for c in ew.build_by_category(dom)}
    assert dom["Large Multi-Family (5+ units)"]["median_change_eur_per_dwelling"] is None
    assert dom["Large Multi-Family (5+ units)"]["share_dwellings_paying_more_pct"] is None
    assert dom["Large Multi-Family (5+ units)"]["household_median_change_pct"] is None


def test_per_dwelling_figures_need_eleven_parcels_with_dwellings():
    # nine empty parcels plus two blocks reach 11 parcels but describe two buildings
    rows = ([dict(property_category="Large Multi-Family (5+ units)", tax_change=0.0,
                  tax_change_pct=0.0, n_dwellings=0.0)] * 9
            + [dict(property_category="Large Multi-Family (5+ units)", tax_change=-500.0,
                    tax_change_pct=-10.0, n_dwellings=50.0)] * 2)
    cat = ew.build_by_category(pd.DataFrame(rows))[0]
    assert cat["household_median_change_pct"] is None
    assert cat["share_dwellings_paying_more_pct"] is None
    assert cat["median_change_eur_per_dwelling"] is None


def test_per_dwelling_figures_blank_a_building_with_over_a_tenth_of_dwellings():
    rows = ([dict(property_category="Large Multi-Family (5+ units)", tax_change=100.0,
                  tax_change_pct=5.0, n_dwellings=10.0)] * 15
            + [dict(property_category="Large Multi-Family (5+ units)", tax_change=-900.0,
                    tax_change_pct=-12.0, n_dwellings=30.0)])        # 30 of 180 dwellings
    cat = ew.build_by_category(pd.DataFrame(rows))[0]
    assert cat["household_median_change_pct"] is None and cat["dwellings"] is None


def test_category_share_of_dwellings_paying_more_weights_by_dwellings():
    # most parcels (houses) pay more, but most dwellings (in blocks) pay less
    rows = ([dict(property_category="Condominium", tax_change=50.0, tax_change_pct=5.0,
                  n_dwellings=2.0)] * 10
            + [dict(property_category="Condominium", tax_change=-80.0, tax_change_pct=-8.0,
                    n_dwellings=4.0)] * 5)
    cat = ew.build_by_category(pd.DataFrame(rows))[0]
    assert cat["share_paying_more_pct"] == round(100 * 10 / 15, 1)       # parcels: 66.7
    assert cat["share_dwellings_paying_more_pct"] == 50.0               # 20 of 40 dwellings
    assert cat["household_median_change_pct"] == -8.0


def test_households_sidecar_must_match_its_run(tmp_path, monkeypatch):
    import config
    df = _toy_df()
    df.to_csv(tmp_path / "x.csv", index=False)

    class _Cfg:
        insee_code, name, departement = "00000", "X", "00"
    monkeypatch.setitem(config.COMMUNES, "x", _Cfg())
    side = pd.DataFrame({"new_tax": df["new_tax"], "n_dwellings": [1.0, 0.0, 0.0, 12.0],
                         "dwellings_imputed": False})
    side.to_csv(tmp_path / "x.households.csv", index=False)
    import hashlib
    sha = hashlib.sha256((tmp_path / "x.csv").read_bytes()).hexdigest()
    (tmp_path / "x.households.meta.json").write_text(json.dumps({"export_sha256": sha}))
    out = ew.load_parcels("x", out_dir=str(tmp_path))
    assert list(out["n_dwellings"]) == [1.0, 0.0, 0.0, 12.0]
    side.assign(new_tax=side["new_tax"] + 5).to_csv(tmp_path / "x.households.csv", index=False)
    with pytest.raises(ValueError):
        ew.load_parcels("x", out_dir=str(tmp_path))
    # a re-run export no longer matches the recorded hash
    side.to_csv(tmp_path / "x.households.csv", index=False)
    df.assign(new_tax=df["new_tax"] + 0).to_csv(tmp_path / "x.csv", index=False, float_format="%.3f")
    with pytest.raises(ValueError):
        ew.load_parcels("x", out_dir=str(tmp_path))


def test_quintile_group_figures_withheld_for_small_or_dominated_groups():
    def rows(n_houses, block_flats, nan_count=False):
        out = []
        for q in range(5):
            for i in range(n_houses):
                out.append(dict(property_category="Single Family Residential",
                                current_tax=1000.0, tax_change=50.0, tax_change_pct=5.0,
                                n_dwellings=np.nan if (nan_count and i == 0) else 1.0,
                                median_income=20000.0 + 10 * q + 5 * (i % 2)))
            out.append(dict(property_category="Large Multi-Family (5+ units)",
                            current_tax=9000.0, tax_change=-900.0, tax_change_pct=-10.0,
                            n_dwellings=block_flats, median_income=20000.0 + 10 * q + 5))
        return pd.DataFrame(out)
    ok = ew.build_by_income_quintile(rows(20, 2.0))[0]            # block = 2/22
    assert ok["household_median_change_pct"] == 5.0 and ok["total_change_pct"] is not None
    tenth = ew.build_by_income_quintile(rows(20, 10.0))[0]        # block = 10/30, over a tenth
    assert tenth["household_median_change_pct"] is None and tenth["total_change_pct"] is None
    small = ew.build_by_income_quintile(rows(5, 10.0))[0]           # 6 parcels
    assert small["total_change_pct"] is None and small["dwellings"] is None
    dominated = ew.build_by_income_quintile(rows(20, 50.0))[0]       # block = 50/70
    assert dominated["household_median_change_pct"] is None
    assert dominated["dwellings"] is None and dominated["total_change_pct"] is None
    partial = ew.build_by_income_quintile(rows(20, 2.0, nan_count=True))[0]
    assert partial["household_median_change_pct"] is None
    assert partial["total_change_pct"] is not None


def test_guard_rejects_nested_values_in_quintile_rows():
    payload = {"by_income_quintile": [{"quintile": 1, "dwellings": [1, 2, 3]}]}
    with pytest.raises(AssertionError):
        ew.assert_aggregate_only(payload)


def test_baseline_sensitivity_changes_only_todays_tax():
    df = _toy_df()
    assert ew.build_baseline_sensitivity(df) is None          # no lower bound in the run
    # lower bound: less professional tax today, same total (revenue-neutral)
    low = df.assign(current_tax_low=[1200.0, 50.0, 1600.0, 1000.0])
    b = ew.build_baseline_sensitivity(low)
    assert b["pro_scale_central"] > b["pro_scale_low"]
    central = ew._sensitivity_summary(df, (df.new_tax - df.current_tax).to_numpy(), 0.0, 3850.0)
    assert b["central"]["share_paying_more_pct"] == central["share_paying_more_pct"]
    # lower professional tax today: the commercial parcel now pays more
    # (1 600 -> 1 900), the house gains more (1 200 -> 900)
    assert b["low"]["share_paying_more_pct"] == 50.0           # vacant + commercial
    payload = {"baseline_sensitivity": b}
    ew.assert_aggregate_only(payload)
    json.dumps(payload, allow_nan=False)
    bad = {"baseline_sensitivity": {**b, "parcels": [1, 2]}}
    with pytest.raises(AssertionError):
        ew.assert_aggregate_only(bad)
    leak = {"baseline_sensitivity": {**b, "low": {**b["low"], "idpar": "x"}}}
    with pytest.raises(AssertionError):
        ew.assert_aggregate_only(leak)
    row = (b["low"]["by_category"] or [{}])[0]
    for smuggle in ({**b["low"], "by_category": [{**row, "median_change_eur": list(range(60))}]},
                    {**b["low"], "gross_pct_of_levy": [1, 2, 3]},
                    {**b["low"], "share_paying_more_pct": {"x": 1}}):
        with pytest.raises(AssertionError):
            ew.assert_aggregate_only({"baseline_sensitivity": {**b, "low": smuggle}})
    with pytest.raises(AssertionError):
        ew.assert_aggregate_only({"baseline_sensitivity": {**b, "pro_scale_low": "1"}})
    # the second column names its source; anything else is refused
    assert b["low_source"] == "cfe_raw"
    assert ew.build_baseline_sensitivity(low, low_source="th2017")["low_source"] == "th2017"
    with pytest.raises(AssertionError):
        ew.assert_aggregate_only({"baseline_sensitivity": {**b, "low_source": "<x>"}})
    # no real lower bound: nothing published
    assert ew.build_baseline_sensitivity(df.assign(current_tax_low=df["current_tax"])) is None
    # a territory member without the figures: a clear error naming it
    mixed = low.assign(_commune=["a", "a", "b", "b"],
                       current_tax_low=[1200.0, 50.0, None, None])
    with pytest.raises(ValueError, match="b"):
        ew.build_baseline_sensitivity(mixed)


def test_lower_bound_sidecar_must_be_revenue_neutral(tmp_path, monkeypatch):
    import config
    import hashlib
    df = _toy_df()
    df.to_csv(tmp_path / "x.csv", index=False)

    class _Cfg:
        insee_code, name, departement = "00000", "X", "00"
    monkeypatch.setitem(config.COMMUNES, "x", _Cfg())
    sha = hashlib.sha256((tmp_path / "x.csv").read_bytes()).hexdigest()
    (tmp_path / "x.households.meta.json").write_text(json.dumps({"export_sha256": sha}))
    side = pd.DataFrame({"new_tax": df["new_tax"], "n_dwellings": [1.0, 0.0, 0.0, 12.0],
                         "current_tax_low": [1200.0, 50.0, 1600.0, 1000.0]})
    side.to_csv(tmp_path / "x.households.csv", index=False)
    out = ew.load_parcels("x", out_dir=str(tmp_path))
    assert list(out["current_tax_low"]) == [1200.0, 50.0, 1600.0, 1000.0]
    for bad in ([1200.0, 50.0, 1600.0, 9000.0],      # total off
                [2900.0, 50.0, -100.0, 1000.0],      # negative, same total
                [1250.0, 0.0, 1600.0, 1000.0]):      # untaxed parcel moved
        side.assign(current_tax_low=bad).to_csv(tmp_path / "x.households.csv", index=False)
        with pytest.raises(ValueError):
            ew.load_parcels("x", out_dir=str(tmp_path))


def test_small_groups_are_merged_not_left_to_subtraction():
    # nine parcels under 10 % building value, as in Cahors: merged with a
    # neighbour, so no total minus the others reveals them
    n = 200
    df = pd.DataFrame({
        "taxable_land_value": [100.0] * n, "taxable_improvement_value": [300.0] * n,
        "tax_change": [5.0] * n, "tax_change_pct": [1.0] * n,
        "property_category": ["Condominium"] * (n - 3) + ["Industrial"] * 3,
    })
    df.loc[:8, "taxable_improvement_value"] = 5.0             # < 10 %, 9 parcels
    df.loc[9:29, "taxable_improvement_value"] = 20.0          # 10-25 %, 21 parcels
    df.loc[30:39, "taxable_improvement_value"] = 0.0          # vacant, 10 parcels
    b = {r["bucket"]: r for r in ew.build_buckets(df)}
    assert all(r["parcels"] == 0 or r["parcels"] >= ew.MIN_GROUP_PARCELS for r in b.values())
    assert sum(r["parcels"] for r in b.values()) == n
    assert b["vacant+lt10"]["label"].startswith("Nu ou sous-bâti")
    assert b["ge50"]["value_eur"] == round(b["ge50"]["value_eur"], -3)
    # small categories join "Other": three industrial parcels are not shown apart
    c = {r["category"]: r for r in ew.build_by_category(df)}
    assert "Industrial" not in c and c["Other"]["parcels"] == 3
    assert all(c["Other"][k] is None for k in ew.SMALL_GROUP_BLANK["by_category"])
    # a commune too small for any group publishes counts only
    assert all(r["value_eur"] is None for r in ew.build_buckets(df.head(8)))


def _band_df(n=40):
    """n parcels in each building-share band, all alike within a band."""
    imp = np.repeat([0.0, 5.0, 20.0, 60.0, 300.0], n)
    d = pd.DataFrame({"taxable_land_value": 100.0, "taxable_improvement_value": imp})
    d["property_category"] = np.where(imp == 0, "Vacant Land", "Condominium")
    d["current_tax"] = 1.0 + imp / 100
    d["new_tax"] = 2.0
    d["tax_change"] = d["new_tax"] - d["current_tax"]
    d["tax_change_pct"] = 100 * d["tax_change"] / d["current_tax"]
    return d


def _bands(df):
    return {r["bucket"]: r["parcels"] for r in ew.build_buckets(df)}


ALL_BANDS = {"vacant": 40, "lt10": 40, "r10_25": 40, "r25_50": 40, "ge50": 40}


def test_even_bands_are_published_apart():
    assert _bands(_band_df()) == ALL_BANDS


@pytest.mark.parametrize("col, big", [
    ("taxable_land_value", 600.0),      # value (its 5 € of building keep it under 10 %)
    ("tax_change", -8.0),               # the size of a change counts, not its sign
    ("current_tax", 20.0),
    ("new_tax", 20.0),
])
def test_a_band_dominated_by_one_parcel_is_merged(col, big):
    df = _band_df()
    df.loc[df.index[df["taxable_improvement_value"] == 5.0][0], col] = big
    # one merge is not always enough: whatever is left must comply
    bands = _bands(df)
    assert "lt10" not in bands and sum(bands.values()) == 200
    base = df["taxable_land_value"] + df["taxable_improvement_value"]
    ratio = df["taxable_improvement_value"] / base
    groups = ew._bucket_groups(ratio, ew._bucket_amounts(df))
    assert len(groups) > 1
    for _, _, mask in groups:
        for a in ew._bucket_amounts(df):
            assert a[mask].max() <= ew.MAX_PARCEL_TAX_SHARE * a[mask].sum()


def test_a_parcel_at_exactly_a_tenth_stays():
    df = _band_df()
    i = df.index[df["taxable_improvement_value"] == 0.0]
    df.loc[i, "new_tax"] = 9.0
    df.loc[i[0], "new_tax"] = 39.0       # 39 of 390
    assert _bands(df) == ALL_BANDS
    df.loc[i[0], "new_tax"] = 39.1
    assert "vacant" not in _bands(df)


def test_withheld_vacant_total_hides_the_vacant_band():
    # the category is dominated (one parcel, 11 % of its tax today), but two
    # building-less parcels of another category dilute the band below a tenth
    df = _band_df()
    v = df.index[df["taxable_improvement_value"] == 0.0]
    df.loc[v[:8], "property_category"] = "Other"
    df.loc[v[-1], "current_tax"] = 4.0   # 4 of 35 in the category, 4 of 43 in the band
    row = {r["category"]: r for r in ew.build_by_category(df)}["Vacant Land"]
    assert row["total_change_pct"] is None and row["total_change_eur"] is None
    bands = _bands(df)
    assert "vacant" not in bands and bands["vacant+lt10"] == 80


@pytest.mark.parametrize("lt10", [0, 1, 10, 11])
def test_a_merge_with_a_near_empty_band_hides_nothing(lt10):
    # with few parcels in the next band, "vacant+lt10" is the vacant band renamed
    df = _band_df()
    v = df.index[df["taxable_improvement_value"] == 0.0]
    df.loc[v[-1], "current_tax"] = 4.5   # 10.3 % of the category, 8 % once merged
    df = df.drop(df.index[df["taxable_improvement_value"] == 5.0][lt10:])
    bands = _bands(df)
    first = "vacant+lt10" if lt10 == 11 else "vacant+lt10+r10_25"
    assert bands[first] == (51 if lt10 == 11 else 80 + lt10)
    ew._check_small_groups({"by_category": ew.build_by_category(df),
                            "by_improvement_ratio": ew.build_buckets(df)})


def test_guard_refuses_the_vacant_band_beside_a_withheld_total():
    cat = {"category": "Vacant Land", "parcels": 53, "total_change_pct": None,
           "total_change_eur": None}
    band = {"bucket": "vacant", "parcels": 55, "value_eur": 1000.0}
    rest = {"bucket": "ge50", "parcels": 100, "value_eur": 1000.0}
    bad = {"by_category": [cat], "by_improvement_ratio": [band, rest]}
    with pytest.raises(AssertionError, match="withheld vacant-land total"):
        ew._check_small_groups(bad)
    renamed = {**band, "bucket": "vacant+lt10", "parcels": 63}      # 10 others
    with pytest.raises(AssertionError, match="withheld vacant-land total"):
        ew._check_small_groups({**bad, "by_improvement_ratio": [renamed, rest]})
    ew._check_small_groups({**bad, "by_improvement_ratio": [{**renamed, "parcels": 64}, rest]})
    # a lone band is fine only when it is the whole commune
    alone = {**bad, "by_improvement_ratio": [band]}
    ew._check_small_groups({**alone, "headline": {"parcels_modeled": 55}})
    with pytest.raises(AssertionError, match="withheld vacant-land total"):
        ew._check_small_groups({**alone, "headline": {"parcels_modeled": 292}})
    ew._check_small_groups({**bad, "by_improvement_ratio": [{**band, "parcels": 0, "value_eur": 0.0}, rest]})
    ew._check_small_groups({**bad, "by_category": [{**cat, "total_change_eur": 5000.0}]})


@pytest.mark.parametrize("names", [
    ["Vacant"], ["vacant+r10_25"], ["lt10+vacant"], ["vacant+vacant"], ["vacant", "vacant+lt10"], [""],
])
def test_guard_refuses_a_relabelled_band(names):
    rows = [{"bucket": b, "parcels": 100, "value_eur": 1000.0} for b in names]
    with pytest.raises(AssertionError, match="known bands"):
        ew._check_small_groups({"by_improvement_ratio": rows})


def test_small_group_guard():
    ew._check_small_groups({"by_improvement_ratio": [
        {"bucket": "ge50", "parcels": 500, "value_eur": 1000.0}]})
    with pytest.raises(AssertionError):
        ew._check_small_groups({"by_improvement_ratio": [
            {"bucket": "lt10", "parcels": 9, "value_eur": 563_000.0}]})
    with pytest.raises(AssertionError):          # a row must carry its count
        ew._check_small_groups({"by_improvement_ratio": [{"bucket": "x", "value_eur": 1.0}]})
    cat = {"category": "Other", "parcels": 3, "median_change_pct": None, "median_change_eur": None,
           "count_paying_more": None, "share_paying_more_pct": None}
    leg = {"by_category": [{"category": "Other", "median_change_pct": 2.0}]}
    with pytest.raises(AssertionError):
        ew._check_small_groups({"by_category": [cat], "headline_sensitivity": {"low": leg}})
    q = {"quintile": 1, "parcels": 5, "median_change_pct": None,
         "median_change_pct_residential": 3.0}
    with pytest.raises(AssertionError):
        ew._check_small_groups({"by_income_quintile": [q]})
    q["median_change_pct_residential"] = None
    qleg = {"by_income_quintile": [{"quintile": 1, "total_change_pct": -4.0}]}
    with pytest.raises(AssertionError):
        ew._check_small_groups({"by_income_quintile": [q], "baseline_sensitivity": {"low": qleg}})


def test_small_group_guard_accepts_an_empty_band():
    # no parcel under 10 % building value: the band's zeros describe nobody
    df = pd.DataFrame({
        "taxable_land_value": [100.0] * 20, "taxable_improvement_value": [300.0] * 20,
        "tax_change": [5.0] * 20,
    })
    rows = ew.build_buckets(df)
    assert [r["parcels"] for r in rows if r["bucket"] == "lt10"] == [0]
    ew._check_small_groups({"by_improvement_ratio": rows})
    # but an empty group with a real figure is still a leak
    with pytest.raises(AssertionError):
        ew._check_small_groups({"by_improvement_ratio": [
            {"bucket": "lt10", "parcels": 0, "value_eur": 563_000.0}]})


def test_every_published_payload_passes_the_guards():
    # the committed site data, not just fresh exports: a hand edit or a stale
    # file must not reach the site with a small group's figures
    from pathlib import Path
    skip = {"index.json", "yields.json", "ingestion_register.json"}
    files = [f for f in (Path(__file__).parent / "site/public/data").glob("*.json")
             if f.name not in skip and not f.name.endswith(".validation.json")]
    assert files
    for f in files:
        ew.assert_aggregate_only(json.loads(f.read_text(encoding="utf-8")))


def test_built_at_cap_counts_the_residual_clip_when_the_sidecar_has_it():
    """Under site value a parcel's own land share is not clipped and may pass
    the bound; the indicator must count the clip on the residual instead."""
    n = 40
    df = pd.DataFrame({"taxable_land_value": [95.0] * n,       # share 0.95 everywhere
                       "taxable_improvement_value": [5.0] * n})
    assert ew.built_at_cap_pct(df) == 100.0                      # old runs: by share
    df["residual_at_cap"] = [True] * 4 + [False] * (n - 4)
    assert ew.built_at_cap_pct(df) == 10.0                       # 4 of 40 residuals clipped


def test_category_total_shows_where_the_levy_goes():
    # most houses pay a little less, a few pay much more: median down, total up
    rows = ([dict(property_category="Single Family Residential", current_tax=1000.0,
                  new_tax=950.0, tax_change=-50.0, tax_change_pct=-5.0)] * 16
            + [dict(property_category="Single Family Residential", current_tax=1000.0,
                    new_tax=1600.0, tax_change=600.0, tax_change_pct=60.0)] * 4)
    cat = ew.build_by_category(pd.DataFrame(rows))[0]
    assert cat["median_change_pct"] == -5.0
    assert cat["total_change_pct"] == round(100 * (16 * -50 + 4 * 600) / 20000, 1)   # +8.0
    assert cat["total_change_eur"] is None            # % only where a % exists


def test_category_total_withheld_when_one_parcel_dominates_and_in_euros_for_vacant_land():
    base = dict(property_category="Industrial", current_tax=1000.0, new_tax=900.0,
                tax_change=-100.0, tax_change_pct=-10.0)
    big = dict(base, current_tax=50000.0, new_tax=20000.0, tax_change=-30000.0, tax_change_pct=-60.0)
    cat = ew.build_by_category(pd.DataFrame([base] * 15 + [big]))[0]
    assert cat["total_change_pct"] is None and cat["total_change_eur"] is None
    vac = dict(property_category="Vacant Land", current_tax=0.0, new_tax=200.0,
               tax_change=200.0, tax_change_pct=np.nan)
    v = ew.build_by_category(pd.DataFrame([vac] * 12))[0]
    assert v["total_change_pct"] is None and v["total_change_eur"] == 2000.0
    small = ew.build_by_category(pd.DataFrame([vac] * 5 + [dict(vac, property_category="Commercial",
                                                                  current_tax=100.0)] * 12))
    assert all(r["total_change_eur"] is None for r in small if r["parcels"] < 11)


def test_a_withheld_category_total_cannot_be_recovered_from_the_others():
    # revenue-neutral commune: houses +4,000 €, flats −1,500 €, one dominated
    # industrial category −4,500 € (withheld), vacant land +2,000 €
    house = dict(property_category="Single Family Residential", current_tax=1000.0,
                 new_tax=1200.0, tax_change=200.0, tax_change_pct=20.0)
    flat = dict(property_category="Condominium", current_tax=1000.0, new_tax=900.0,
                tax_change=-100.0, tax_change_pct=-10.0)
    ind = dict(property_category="Industrial", current_tax=1000.0, new_tax=1000.0,
               tax_change=0.0, tax_change_pct=0.0)
    big = dict(ind, current_tax=20000.0, new_tax=15500.0, tax_change=-4500.0,
               tax_change_pct=-22.5)
    vac = dict(property_category="Vacant Land", current_tax=0.0, new_tax=2000.0 / 12,
               tax_change=2000.0 / 12, tax_change_pct=np.nan)
    df = pd.DataFrame([house] * 20 + [flat] * 15 + [ind] * 15 + [big] + [vac] * 12)
    assert abs(df["tax_change"].sum()) < 1e-6                  # neutral by construction
    rows = {r["category"]: r for r in ew.build_by_category(df)}
    assert rows["Industrial"]["total_change_pct"] is None      # withheld
    # no category publishes both, and only vacant land (no % possible) gives euros
    assert all(r["total_change_pct"] is None or r["total_change_eur"] is None
               for r in rows.values())
    assert [c for c, r in rows.items() if r["total_change_eur"] is not None] == ["Vacant Land"]
    # so the euro sum of the published totals says nothing about the withheld one
    payload_rows = list(rows.values())
    bad = [dict(r) for r in payload_rows]
    bad[0]["total_change_pct"], bad[0]["total_change_eur"] = 5.0, 1000.0
    try:
        ew._check_small_groups({"by_category": bad})
    except AssertionError:
        pass
    else:
        raise AssertionError("a row with both totals passed the guard")
    ew._check_small_groups({"by_category": payload_rows})


def test_income_quintile_exports_dwelling_weighted_metrics():
    # Each quintile has 12 houses (+10 %, 1 dwelling each) and 10 blocks (-20 %,
    # 10 dwellings each), across 2 distinct IRIS incomes per quintile (10 total).
    # Each block holds 10/112 = 8.9 % <= MAX_DWELLING_SHARE (10 %), so household
    # metrics are disclosable.
    houses = dict(property_category="Single Family Residential", current_tax=1000.0,
                  tax_change=100.0, tax_change_pct=10.0, n_dwellings=1.0)
    block = dict(property_category="Large Multi-Family (5+ units)", current_tax=20000.0,
                 tax_change=-4000.0, tax_change_pct=-20.0, n_dwellings=10.0)
    rows = []
    for q in range(5):
        for i, r in enumerate([houses] * 12 + [block] * 10):
            rows.append({**r, "median_income": 20000.0 + 1000 * q + 500 * (i % 2),
                         "_commune": "c1"})
    df = pd.DataFrame(rows)

    q_rows = ew.build_by_income_quintile(df)
    assert q_rows is not None and len(q_rows) == 5
    q1 = q_rows[0]
    assert q1["parcels"] == 22
    assert q1["median_change_pct_residential"] == 10.0
    assert q1["dwellings"] == 112
    assert q1["household_median_change_pct"] == -20.0
    assert q1["share_dwellings_paying_more_pct"] == round(100.0 * 12 / 112, 1)

    within_rows, cov = ew.build_by_income_quintile_within(df)
    assert cov == 100.0 and within_rows is not None
    assert within_rows[0]["dwellings"] == 112
    assert within_rows[0]["household_median_change_pct"] == -20.0
    assert within_rows[0]["share_dwellings_paying_more_pct"] == round(100.0 * 12 / 112, 1)

    # Dominance guard: one block > 10 % of dwellings blanks all household fields.
    dom = df.copy()
    dom.loc[dom["property_category"] == "Large Multi-Family (5+ units)", "n_dwellings"] = 1.0
    dom.loc[12, "n_dwellings"] = 100.0  # 100 / 121 = 82.6 % in Q1
    dom_q1 = ew.build_by_income_quintile(dom)[0]
    assert dom_q1["household_median_change_pct"] is None
    assert dom_q1["share_dwellings_paying_more_pct"] is None
    assert dom_q1["dwellings"] is None

    # Older runs without n_dwellings leave share_dwellings_paying_more_pct unset.
    no_dw = ew.build_by_income_quintile(df.drop(columns="n_dwellings"))[0]
    assert no_dw["share_dwellings_paying_more_pct"] is None


def test_sensitivity_bands_export_per_dwelling_metrics_and_pass_guard():
    df = _solved_frame(n=500, seed=11)
    rng = np.random.default_rng(11)
    # Attach disclosable dwelling counts on residential parcels (<= 10 % per parcel).
    df["n_dwellings"] = np.where(
        df["property_category"] == "Single Family Residential", 1.0,
        np.where(df["property_category"] == "Condominium",
                 rng.integers(2, 5, len(df)).astype(float), 0.0),
    )
    sens = ew.build_headline_sensitivity(df, ratio=4.0)
    central_cat = {r["category"]: r for r in ew.build_by_category(df)}
    central_q = {r["quintile"]: r for r in ew.build_by_income_quintile(df)}

    for leg in ("base", "low", "high"):
        assert sens[leg]["by_category"]
        for row in sens[leg]["by_category"]:
            for key in ("household_median_change_pct",
                        "median_change_eur_per_dwelling",
                        "share_dwellings_paying_more_pct"):
                assert key in row
        assert sens[leg]["by_income_quintile"]
        for qrow in sens[leg]["by_income_quintile"]:
            assert "household_median_change_pct" in qrow
            assert "share_dwellings_paying_more_pct" in qrow

    # Base sensitivity leg matches central per-dwelling figures.
    for row in sens["base"]["by_category"]:
        c = central_cat[row["category"]]
        assert row["household_median_change_pct"] == c["household_median_change_pct"]
        assert row["share_dwellings_paying_more_pct"] == c["share_dwellings_paying_more_pct"]
        if c["median_change_eur_per_dwelling"] is None:
            assert row["median_change_eur_per_dwelling"] is None
        else:
            assert abs(row["median_change_eur_per_dwelling"] - c["median_change_eur_per_dwelling"]) <= 1
    for qrow in sens["base"]["by_income_quintile"]:
        cq = central_q[qrow["quintile"]]
        assert qrow["household_median_change_pct"] == cq["household_median_change_pct"]
        assert qrow["share_dwellings_paying_more_pct"] == cq["share_dwellings_paying_more_pct"]

    payload = {
        "commune_key": "x",
        "headline_sensitivity": sens,
        "by_category": ew.build_by_category(df),
        "by_income_quintile": ew.build_by_income_quintile(df),
    }
    ew.assert_aggregate_only(payload)
