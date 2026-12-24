"""
Core estimation steps for LVTShift-FR.

Pipeline:  parcels + buildings -> improvement value
           DVF sales           -> hedonic market value surface
           residual            -> land value (with anchors & sensitivity)
           REI + VLC proxy     -> current tax per parcel

Every function takes/returns plain DataFrames so the output plugs
directly into LVTShift's solvers (model_full_building_abatement for the
land-only tax) and save_standard_export.
"""

import numpy as np
import pandas as pd

# ------------------------------------------------------------------ #
# 1. Improvement (building) values
# ------------------------------------------------------------------ #

def maintenance_weight(parcels: pd.DataFrame, surface: pd.DataFrame, cfg,
                       area_col: str = "iris") -> pd.Series:
    """
    Per-parcel weight w in [0, 1] of the maintained-stock effective-age rule.

    q = median hedonic €/m² (habitable) of the parcel's area (IRIS when
    known, else the whole commune) ÷ cfg.construction_cost_eur_m2 (per gross
    m²). The mixed basis is deliberate: dep_q_ramp was calibrated on it, and
    restating q per habitable m² would silently retune the rule; w ramps linearly from 0 at
    cfg.dep_q_ramp[0] to 1 at cfg.dep_q_ramp[1]. Taking q at area level, not
    per parcel, keeps a local land-price rise from being read as a newer
    building, and the ramp avoids a cliff between neighbouring parcels.

    Returns a Series indexed by idpar.
    """
    ramp = tuple(cfg.dep_q_ramp)
    if len(ramp) != 2:
        raise ValueError(f"dep_q_ramp must be (low, high), got {cfg.dep_q_ramp!r}")
    lo, hi = float(ramp[0]), float(ramp[1])
    if not (np.isfinite(lo) and np.isfinite(hi) and lo < hi):
        raise ValueError(f"dep_q_ramp must be finite and increasing, got {cfg.dep_q_ramp!r}")
    cost = float(cfg.construction_cost_eur_m2)
    if not (np.isfinite(cost) and cost > 0):
        raise ValueError("construction_cost_eur_m2 must be finite and positive")
    extra = [c for c in (area_col, "category_fr") if c in parcels.columns]
    p = market_value(parcels[["idpar", "cell", "type_local"] + extra]
                     .assign(floor_area_m2=1.0), surface)
    # The area price is read from built parcels only: vacant plots carry a
    # placeholder type_local and would otherwise drag the median towards the
    # flat price in house-dominated areas. Vacant plots inherit their area's
    # weight (it is unused for them, having no building to depreciate).
    built = (p["category_fr"].notna() & (p["category_fr"] != "terrain_nu")) \
        if "category_fr" in p.columns else pd.Series(True, index=p.index)
    ref = p[built] if built.any() else p
    commune_median = ref["market_value"].median()
    if area_col in p.columns:
        area_median = ref.groupby(area_col, observed=True)["market_value"].median()
        price = p[area_col].map(area_median).astype(float).fillna(commune_median)
    else:
        price = pd.Series(commune_median, index=p.index)
    q = price / cost
    w = ((q - lo) / (hi - lo)).clip(0.0, 1.0).fillna(0.0)
    out = pd.Series(w.values, index=p["idpar"].values, name="maint_weight")
    # one weight per parcel even if the surface ever carried duplicate keys
    return out[~out.index.duplicated()]


def habitable_basis(p: pd.DataFrame, cfg) -> pd.DataFrame:
    """
    Restate improvement_value on habitable area, the basis DVF prices use.

    improvement_value arrives as cost per gross m² × the model's floor area.
    The model's floor area overstates true gross area (BD TOPO counts
    non-habitable levels), so it is converted to habitable area with the
    measured cfg.net_to_gross and priced at the cost per habitable m²
    (cost ÷ cfg.cost_net_to_gross): improvement × net_to_gross ÷
    cost_net_to_gross, by type_local (unlisted types use 'Appartement').
    Houses are priced at cfg.house_cost instead of the commune cost
    (improvement_value is linear in cost, so the ratio rescales it).
    Adds habitable_area_m2; floor_area_m2 is left as is.
    """
    ntg = _check_net_to_gross(cfg.net_to_gross)
    cntg = _check_net_to_gross(cfg.cost_net_to_gross)
    t = p["type_local"]
    r = t.map(ntg).fillna(ntg["Appartement"]).astype(float)
    rc = t.map(cntg).fillna(cntg["Appartement"]).astype(float)
    house = float(getattr(cfg, "house_cost", cfg.construction_cost_eur_m2))
    cost = float(cfg.construction_cost_eur_m2)
    if not (np.isfinite(house) and house > 0 and np.isfinite(cost) and cost > 0):
        raise ValueError("construction costs must be finite and positive")
    is_house = t.eq("Maison").fillna(False).to_numpy(dtype=bool)
    k = np.where(is_house, house / cost, 1.0)
    # parcels valued by replacement cost (sheds…) never meet a DVF habitable
    # price: their building stays on its own floor area
    drc = (p["valuation"].eq("drc").fillna(False).to_numpy(dtype=bool)
           if "valuation" in p.columns else np.zeros(len(p), dtype=bool))
    factor = np.where(drc, 1.0, r / rc * k)
    out = p.copy()
    out["improvement_value"] = out["improvement_value"] * factor
    out["habitable_area_m2"] = out["floor_area_m2"] * np.where(drc, 1.0, r)
    return out


# Storey imputation when BD TOPO has no nombre_d_etages (never filled for
# annexes, light structures or buildings unmatched to the fichiers fonciers).
# Height ÷ 3 m suits housing (measured 2.65 m per storey) but turns a 14 m
# single-storey warehouse into five storeys; ~90 % of shed area with a known
# count has one level (docs/research/nonres-valuation-2025.md §1).
ONE_LEVEL_NATURES = frozenset({"Industriel, agricole ou commercial", "Serre", "Silo"})
ONE_LEVEL_USAGES = frozenset({"Annexe", "Agricole", "Industriel", "Sportif", "Religieux"})
COMMERCIAL_USAGE = "Commercial et services"
COMMERCIAL_ONE_LEVEL_BELOW_M = 7.0     # shop / hall below this height
COMMERCIAL_M_PER_LEVEL = 3.5           # offices above it
RESIDENTIAL_M_PER_LEVEL = 3.0
MAX_HEIGHT_M = 350.0                   # taller than any French building: corrupt
MAX_LEVELS = 100.0


def impute_levels(b: pd.DataFrame) -> pd.Series:
    """
    Storey count for buildings whose BD TOPO nombre_d_etages is missing.

    b: building rows with height_m and, when available, usage, nature and
    construction_legere (older frames without them fall back to height ÷ 3 m).

      * shed natures (Industriel/agricole/commercial, Serre, Silo), light
        structures, and usages Annexe/Agricole/Industriel/Sportif/Religieux
        -> 1 level, whatever the height;
      * other Commercial et services -> 1 level below 7 m, else height ÷ 3.5 m;
      * everything else (housing) -> height ÷ 3 m.
    Unknown, zero or implausible (> 350 m) height -> 1 level; at most 100
    levels. Returns a float Series aligned with b.
    """
    h = (pd.to_numeric(b["height_m"], errors="coerce") if "height_m" in b.columns
         else pd.Series(np.nan, index=b.index))
    h = h.where((h > 0) & (h <= MAX_HEIGHT_M))
    usage = b["usage"] if "usage" in b.columns else pd.Series(None, index=b.index)
    nature = b["nature"] if "nature" in b.columns else pd.Series(None, index=b.index)
    # explicit parse: astype(bool) would read the string "false" as True
    light = (b["construction_legere"].map(
                 lambda v: v is True or v is np.True_
                 or (isinstance(v, str) and v.strip().lower() in ("true", "1", "oui")))
             if "construction_legere" in b.columns
             else pd.Series(False, index=b.index))
    one = nature.isin(ONE_LEVEL_NATURES) | usage.isin(ONE_LEVEL_USAGES) | light
    commercial = ~one & usage.eq(COMMERCIAL_USAGE)
    lv = (h / RESIDENTIAL_M_PER_LEVEL).round()
    lv = lv.mask(commercial, np.where(h < COMMERCIAL_ONE_LEVEL_BELOW_M, 1.0,
                                      (h / COMMERCIAL_M_PER_LEVEL).round()))
    lv = lv.mask(one, 1.0)
    return lv.fillna(1.0).clip(lower=1.0, upper=MAX_LEVELS).astype(float)


IAC_NATURE = "Industriel, agricole ou commercial"


def building_type(b: pd.DataFrame) -> pd.Series:
    """
    BUILDING_TYPES key per building, from BD TOPO usage_1 and nature.

    Shed-type natures (Industriel, agricole ou commercial) separate warehouses
    and retail boxes from workshops and offices in ordinary buildings.
    Housing, 'Indifférencié' and unknown usages are 'residential'.
    """
    usage = b["usage"] if "usage" in b.columns else pd.Series(None, index=b.index)
    nature = b["nature"] if "nature" in b.columns else pd.Series(None, index=b.index)
    iac = nature.eq(IAC_NATURE)
    t = pd.Series("residential", index=b.index, dtype=object)
    t = t.mask(iac, "shed")                     # unknown/indifférencié usage
    t = t.mask(usage.eq("Industriel"), np.where(iac, "shed", "workshop"))
    t = t.mask(usage.eq("Commercial et services"), np.where(iac, "retail_box", "office"))
    t = t.mask(usage.eq("Agricole"), "agri_shed")
    t = t.mask(usage.eq("Sportif"), "sports")
    t = t.mask(usage.eq("Annexe"), "annex")
    t = t.mask(usage.eq("Religieux"), "religious")
    t = t.mask(nature.eq("Serre"), "greenhouse")
    return t


def improvement_value(buildings: pd.DataFrame, cfg,
                      maint_weight: pd.Series | None = None) -> pd.DataFrame:
    """
    Depreciated replacement cost per parcel.

    maint_weight: optional per-idpar weight from `maintenance_weight`; when
    given (and cfg.dep_maintained_age_cap is set) age is replaced by the
    effective age w·min(age, cap) + (1−w)·age before depreciating.

    buildings: one row per building, columns
        idpar          parcel id (BDNB/BD TOPO joined to cadastre)
        footprint_m2   ground footprint
        n_levels       storeys (BDNB nb_niveaux, else height/3m)
        year_built     construction year (BDNB / DPE periode; NaN ok)
        usage          residential / commercial / etc. (BDNB usage_principal)

    Non-residential buildings (building_type) take their own cost ratio,
    economic life and floor (config.BUILDING_TYPES); with no construction
    year of their own they are taken at mid-life, not at the commune median
    age (which comes from dwellings). The maintained-stock rule is a housing
    rule and leaves them alone.

    Returns parcel-level frame: idpar, improvement_value, floor_area_m2,
    mean_age, imp_quality ('measured' | 'imputed_age' | 'imputed_levels'),
    building_type and valuation ('residual' | 'drc') of the parcel's largest
    building by floor area, and drc_land ('activity' | 'residential' | None).
    """
    b = buildings.copy()
    quality = pd.Series("measured", index=b.index)

    b["n_levels"] = pd.to_numeric(b["n_levels"], errors="coerce")
    missing_lvl = b["n_levels"].isna() | (b["n_levels"] <= 0)
    b.loc[missing_lvl, "n_levels"] = impute_levels(b.loc[missing_lvl])
    quality[missing_lvl] = "imputed_levels"
    b["n_levels"] = b["n_levels"].fillna(1)

    b["floor_area"] = b["footprint_m2"] * b["n_levels"]

    from config import BUILDING_TYPES
    b["building_type"] = building_type(b)
    spec = b["building_type"].map(BUILDING_TYPES)
    ratio = spec.map(lambda s: s[0]).astype(float)
    life = spec.map(lambda s: s[1]).astype(float).fillna(float(cfg.dep_years))
    floor = spec.map(lambda s: s[2]).astype(float).fillna(float(cfg.dep_floor))
    nonres = b["building_type"].ne("residential")

    ref_year = float(getattr(cfg, "reference_year", 2025))
    age = (ref_year - b["year_built"]).clip(lower=0)
    missing_age = age.isna()
    # housing: commune median age (neighbourhood median would be better);
    # other types: mid-life, since the median comes from dwellings (DPE)
    res_median = age[~nonres].median()
    age = age.mask(missing_age & nonres, life / 2.0)
    age = age.fillna(res_median if pd.notna(res_median) else age.median())
    quality[missing_age & (quality == "measured")] = "imputed_age"

    cap = getattr(cfg, "dep_maintained_age_cap", None)
    if cap is not None and maint_weight is not None:
        if not (isinstance(cap, (int, np.integer)) and cap >= 1):
            raise ValueError(f"dep_maintained_age_cap must be an integer >= 1, got {cap!r}")
        if not maint_weight.index.is_unique:
            raise ValueError("maint_weight must have one entry per idpar")
        w = b["idpar"].map(maint_weight).fillna(0.0).astype(float).clip(0.0, 1.0)
        w = w.where(~nonres, 0.0)               # a housing-market rule
        age = w * age.clip(upper=cap) + (1.0 - w) * age

    dep = (1.0 - (1.0 - floor) * (age / life)).clip(lower=floor, upper=1.0)
    b["imp_value"] = b["floor_area"] * cfg.construction_cost_eur_m2 * ratio * dep
    b["imp_quality"] = quality

    out = b.groupby("idpar").agg(
        improvement_value=("imp_value", "sum"),
        floor_area_m2=("floor_area", "sum"),
        mean_age=("year_built", lambda s: ref_year - s.mean()),
        imp_quality=("imp_quality", lambda s: s.mode().iat[0] if len(s) else "none"),
    ).reset_index()
    dom = (b.sort_values("floor_area", kind="stable", na_position="first")
           .groupby("idpar").tail(1)
           .set_index("idpar")["building_type"])
    out["building_type"] = out["idpar"].map(dom)
    out["valuation"] = out["building_type"].map(lambda t: BUILDING_TYPES[t][3])
    out["drc_land"] = out["building_type"].map(lambda t: BUILDING_TYPES[t][4])
    return out


# ------------------------------------------------------------------ #
# 2. Hedonic market value surface from DVF
# ------------------------------------------------------------------ #

def deflator_factors(cfg, fetch=None) -> dict:
    """{type_local: {year: factor}} bringing each DVF year to reference-year €.

    factor(Y) = annual mean of the area's Notaires-INSEE index in
    cfg.reference_year ÷ its annual mean in Y (config.PRICE_INDEX_IDBANKS).
    Fails loudly if the reference year or any DVF year is missing: deflating
    some years and not others would bias the pooled prices.
    """
    from config import PRICE_INDEX_IDBANKS, price_index_geography
    if fetch is None:
        from ingest import fetch_price_index_annual as fetch
    ref = int(cfg.reference_year)
    apt, house = PRICE_INDEX_IDBANKS[price_index_geography(cfg)]
    out, fetched = {}, {}
    for typ, idbank in (("Appartement", apt), ("Maison", house)):
        if idbank not in fetched:          # one series often serves both types
            fetched[idbank] = fetch(idbank, start=min(cfg.dvf_years))
        avg = fetched[idbank]
        need = sorted({ref, *cfg.dvf_years})
        missing = [y for y in need if y not in avg]
        if missing:
            raise ValueError(f"price index {idbank} lacks full years {missing}")
        out[typ] = {int(y): avg[ref] / avg[y] for y in cfg.dvf_years}
        bad = {y: f for y, f in out[typ].items() if not 0.5 < f < 2.0}
        if bad:      # a few years of house prices never halve or double
            raise ValueError(f"implausible deflator factors from {idbank}: {bad}")
    return out


def _deflator_column(d: pd.DataFrame, deflator: dict) -> pd.Series:
    """Per-sale factor: by type_local and year when the deflator is nested
    ({type: {year: f}}), by year alone for a flat {year: f}; 1.0 if unknown."""
    nested = all(isinstance(v, dict) for v in deflator.values())
    if not nested:
        return d["year"].map(deflator).fillna(1.0)
    f = pd.Series(1.0, index=d.index)
    for typ, by_year in deflator.items():
        m = d["type_local"] == typ
        f[m] = d.loc[m, "year"].map(by_year).fillna(1.0)
    return f


def fit_hedonic(dvf: pd.DataFrame, deflator: dict | None = None):
    """
    Log-linear hedonic on DVF mutations -> predicted €/m² of floor area
    by location cell and property type.

    dvf columns: price, floor_area_m2, type_local ('Maison'/'Appartement'),
                 year, cell (spatial cell id: IRIS, or 200m grid id).

    Deliberately simple (cell fixed effects + type + log area). The point
    is a *transparent, criticisable* baseline; upgrade to GAM / spatial
    smoothing once the demo lands. Multi-parcel and outlier mutations
    must be filtered upstream (see ingest notes).
    """
    d = dvf.dropna(subset=["price", "floor_area_m2", "cell"]).copy()
    d = d[(d.floor_area_m2 > 9) & (d.price > 1_000)]
    if deflator:
        d["price"] = d["price"] * _deflator_column(d, deflator)
    d["log_ppm2"] = np.log(d.price / d.floor_area_m2)

    # cell x type median with shrinkage toward commune-wide type median
    g = d.groupby(["cell", "type_local"])["log_ppm2"].agg(["median", "count"])
    prior = d.groupby("type_local")["log_ppm2"].median()
    k = 8.0  # shrinkage strength (pseudo-observations)
    g["shrunk"] = (g["median"] * g["count"] + prior.reindex(
        g.index.get_level_values(1)).values * k) / (g["count"] + k)
    surface = np.exp(g["shrunk"]).rename("eur_m2").reset_index()
    return surface, d


def _check_net_to_gross(net_to_gross) -> dict:
    """Validate a {type_local: ratio} map (config.check_area_ratios).

    Used for both cfg.net_to_gross and cfg.cost_net_to_gross.
    """
    from config import check_area_ratios
    return dict(check_area_ratios(net_to_gross))


def market_value(parcels: pd.DataFrame, surface: pd.DataFrame,
                 net_to_gross: dict | None = None) -> pd.DataFrame:
    """
    Predicted market value = hedonic €/m² × habitable floor area.

    The hedonic surface is priced per m² of DVF `surface_reelle_bati`
    (habitable area), while floor_area_m2 is BD TOPO footprint × storeys (gross
    external area, walls, stairwells and corridors included). net_to_gross
    ({type_local: habitable ÷ gross}) converts the latter to the former; types
    it does not list use the 'Appartement' ratio (non-residential parcels are
    priced as flats). None keeps the unconverted gross area (tests, legacy).
    """
    p = parcels.merge(surface, on=["cell", "type_local"], how="left")
    # fall back to cell-level mean across types, then commune mean
    cell_mean = surface.groupby("cell")["eur_m2"].mean()
    p["eur_m2"] = p["eur_m2"].fillna(p["cell"].map(cell_mean))
    p["eur_m2"] = p["eur_m2"].fillna(surface["eur_m2"].mean())
    if net_to_gross is None:
        ratio = 1.0
    else:
        ntg = _check_net_to_gross(net_to_gross)
        ratio = p["type_local"].map(ntg).fillna(ntg["Appartement"]).astype(float)
    p["market_value"] = p["eur_m2"] * ratio * p["floor_area_m2"]
    return p


# ------------------------------------------------------------------ #
# 3. Residual land value, anchored
# ------------------------------------------------------------------ #

def _land_value_classified(out: pd.DataFrame, cfg) -> pd.DataFrame:
    """Classify-then-price land value (see THEORY.md). Used when parcels carry a
    `land_type` column (real French runs); the legacy residual path below is
    kept for the synthetic test.

    Expects per-parcel columns set upstream (run_commune):
        land_type   built | constructible | constructible_deferred | open_space
                    | agricultural | natural | unknown
        market_value, improvement_value, parcel_area_m2, floor_area_m2,
        constructible_eur_m2  (AU-discounted development €/m², from DVF TAB),
        ag_eur_m2             (agricultural/natural €/m², from SAFER by dépt).

    Pricing:
      * built (floor_area>0): residual = market − improvement, floored at the
        dirt (agricultural) value, land-share clipped to cfg.land_share_bounds.
      * built and valuation == 'drc' (sheds, retail boxes, farm and sports
        buildings, garage plots): depreciated replacement cost, the standard
        method for property that rarely sells. land = constructible €/m²
        (× cfg.activity_land_ratio for business land) × parcel area, floored
        at the dirt value; in A/N or unzoned land only a yard of
        DRC_CURTILAGE_FACTOR × floor area takes that price, the rest the dirt
        value. market = land + building; no residential price and no
        land-share clip.
      * constructible vacant: land = development €/m² × parcel area.
      * agricultural/natural vacant, and urban open space (land_use.py):
        land = ag €/m² × parcel area.
      * unknown vacant: priced as agricultural (conservative).
    """
    lo, hi = cfg.land_share_bounds
    area = pd.to_numeric(out["parcel_area_m2"], errors="coerce").fillna(0.0)
    ag = pd.to_numeric(out.get("ag_eur_m2"), errors="coerce").fillna(0.0)
    con = pd.to_numeric(out.get("constructible_eur_m2"), errors="coerce").fillna(0.0)
    mv = pd.to_numeric(out["market_value"], errors="coerce").fillna(0.0)
    imp = pd.to_numeric(out["improvement_value"], errors="coerce").fillna(0.0)
    built = pd.to_numeric(out["floor_area_m2"], errors="coerce").fillna(0.0) > 0

    land = pd.Series(0.0, index=out.index)
    flag = out["land_type"].astype("object").copy()

    # built: residual, floored at dirt value, then land-share clipped.
    # Precedence: the agricultural floor is a market observation, the share
    # clip only a sanity device — so where the floor binds, the clip is NOT
    # applied (it would otherwise push land back below the dirt value the
    # floor just imposed, e.g. a cheap building on a large rural parcel).
    resid = (mv - imp).clip(lower=0)
    floor_val = ag * area
    floored = built & (resid < floor_val)
    resid = resid.where(resid >= floor_val, floor_val)
    share = resid / mv.replace(0, np.nan)
    hi_clip = built & (share > hi) & ~floored
    lo_clip = built & (share < lo) & ~floored
    resid = resid.mask(hi_clip, hi * mv).mask(lo_clip, lo * mv)
    land = land.mask(built, resid)
    flag = flag.mask(built, "built_residual")
    flag = flag.mask(floored, "built_floored_ag")
    flag = flag.mask(hi_clip, "built_clipped_high").mask(lo_clip, "built_clipped_low")

    # vacant: price by class. A land_type of 'built' with zero measurable
    # floor area (n_levels=0, sub-threshold intersection) is a degenerate
    # case: priced as dirt like the unknowns, but flagged for what it is.
    no_floor = ~built & out["land_type"].eq("built")
    is_con = ~built & out["land_type"].isin(["constructible", "constructible_deferred"])
    is_un = (~built & ~is_con & ~no_floor
             & ~out["land_type"].isin(["agricultural", "natural", "open_space"]))
    land = land.mask(is_con, con * area)
    land = land.mask(~built & ~is_con, ag * area)   # ag/natural/unknown -> dirt
    flag = flag.mask(is_un, "vacant_unknown_ag")
    flag = flag.mask(no_floor, "built_no_floor")

    # built, valued by depreciated replacement cost (DRC)
    drc = built & (out["valuation"].eq("drc").fillna(False)
                   if "valuation" in out.columns else False)
    if drc.any():
        ratio = float(getattr(cfg, "activity_land_ratio", 1.0))
        activity = (out["drc_land"].eq("activity").fillna(False)
                    if "drc_land" in out.columns else pd.Series(False, index=out.index))
        price = con * np.where(activity, ratio, 1.0)
        # Outside urban zoning (A/N, or no PLU), only the building's yard is
        # building land; the rest of a farm-sized parcel is priced as farmland.
        from config import DRC_CURTILAGE_FACTOR
        # (no zone_typ column at all = zoning not supplied: no yard rule)
        rural_zone = ((out["zone_typ"].isin(["A", "N"]) | out["zone_typ"].isna())
                      if "zone_typ" in out.columns
                      else pd.Series(False, index=out.index))
        floor_area = pd.to_numeric(out["floor_area_m2"], errors="coerce").fillna(0.0)
        yard = np.minimum(area, DRC_CURTILAGE_FACTOR * floor_area)
        yard = yard.where(rural_zone, area)
        drc_land = (price * yard + ag * (area - yard)).clip(lower=ag * area)
        land = land.mask(drc, drc_land)
        flag = flag.mask(drc, "built_drc")

    out["land_value"] = land
    # pre-clip land share (post-floor residual ÷ market), retained so the
    # unclipped distribution promised in the methods docs can be published
    out["land_share_raw"] = share.where(built, 1.0)
    out["improvement_value"] = (mv - land).clip(lower=0).where(built, 0.0)
    if drc.any():
        out.loc[drc, "improvement_value"] = imp[drc]
        mv = mv.mask(drc, land + imp)
    out["market_value"] = mv.where(built, land)
    out["land_share"] = out["land_value"] / out["market_value"].replace(0, np.nan)
    out["lv_flag"] = flag
    return out


def land_value_residual(p: pd.DataFrame, cfg,
                        tab_prices: pd.DataFrame | None = None) -> pd.DataFrame:
    """
    land = market_value - improvement_value, with:
      * floor at vacant-land comparables (tab_prices: cell, eur_m2_land)
        interpolated from terrains-à-bâtir sales in the wider aire urbaine;
      * land share clipped to cfg.land_share_bounds, clip events flagged;
      * vacant parcels valued directly at land comparables.

    Adds: land_value, land_share, lv_flag
          ('residual'|'clipped_low'|'clipped_high'|'vacant_comparable')

    Real French runs supply a `land_type` column and are routed to the
    classify-then-price model (`_land_value_classified`); the body below is the
    legacy single-density path retained for the synthetic test.
    """
    if "land_type" in p.columns:
        return _land_value_classified(p.copy(), cfg)

    out = p.copy()
    out["land_value"] = out["market_value"] - out["improvement_value"]
    out["lv_flag"] = "residual"

    if tab_prices is not None:
        floor = out["cell"].map(tab_prices.set_index("cell")["eur_m2_land"])
        floor_val = (floor * out["parcel_area_m2"]).fillna(0)
        low = out["land_value"] < floor_val
        out.loc[low, "land_value"] = floor_val[low]
        out.loc[low, "lv_flag"] = "clipped_low"

    vacant = out["floor_area_m2"].fillna(0) <= 0
    if tab_prices is not None:
        comp = out.loc[vacant, "cell"].map(tab_prices.set_index("cell")["eur_m2_land"])
        out.loc[vacant, "land_value"] = (comp * out.loc[vacant, "parcel_area_m2"]).fillna(0)
    else:
        # no TAB comparables supplied: value vacant land off the commune's
        # built land-value density (€ land per m² parcel), zone-blind fallback
        dens = (out.loc[~vacant, "land_value"] /
                out.loc[~vacant, "parcel_area_m2"]).median()
        out.loc[vacant, "land_value"] = dens * out.loc[vacant, "parcel_area_m2"]
    out.loc[vacant, "improvement_value"] = 0.0
    out.loc[vacant, "market_value"] = out.loc[vacant, "land_value"]
    out.loc[vacant, "lv_flag"] = "vacant_comparable"

    lo, hi = cfg.land_share_bounds
    share = out["land_value"] / out["market_value"].replace(0, np.nan)
    out["land_share_raw"] = share          # pre-clip share, kept for publication
    high = share > hi
    lowc = (share < lo) & ~vacant
    out.loc[high, "land_value"] = hi * out.loc[high, "market_value"]
    out.loc[lowc, "land_value"] = lo * out.loc[lowc, "market_value"]
    out.loc[high, "lv_flag"] = "clipped_high"
    out.loc[lowc, "lv_flag"] = "clipped_low"

    out["improvement_value"] = (out["market_value"] - out["land_value"]).clip(lower=0)
    out["land_share"] = out["land_value"] / out["market_value"].replace(0, np.nan)
    return out


# Built parcels whose land is the residual (clipped or not) at the existing
# density: the ones site_value_land re-shares. Replacement-cost parcels (sheds,
# retail boxes) and those floored at the farmland value are already priced off
# their plot.
SITE_POOLED_FLAGS = frozenset({"built_residual", "built_clipped_high", "built_clipped_low"})
# After site_value_land: re-shared within the IRIS, or a large non-residential
# site valued at the IRIS's rate (_large_sites)
SITE_VALUED_FLAGS = frozenset({"built_site_value", "built_large_site"})


def _zone_quantile(values: pd.Series, zones: list, q: float, min_n: int) -> pd.Series:
    """Per-row quantile q of `values` within its zone: the finest of `zones`
    (coarse to fine) whose group has at least min_n rows, else all rows."""
    out = pd.Series(values.quantile(q), index=values.index)
    for key in zones:                                  # coarse first, finest wins
        known = key.notna()
        n = key[known].map(key[known].value_counts())
        ok = n[n >= min_n].index
        by_zone = values[ok].groupby(key[ok]).quantile(q)
        out = out.mask(key.index.isin(ok), key.map(by_zone))
    return out


def site_value_land(p: pd.DataFrame, params: dict | None = None) -> pd.DataFrame:
    """
    Land of built parcels as site value: as if vacant, at its zone's typical
    density, instead of in proportion to the floor area standing on it.

    The residual (market value − building cost) makes land proportional to the
    existing floor area, so a low house gets a fraction of the land of a block
    on an identical plot. Within each IRIS (the whole commune where there is
    none) the residual land of the pooled parcels is kept as a total and shared
    again in proportion to

        effective plot area × density ** density_elasticity,
        density = reference FAR of the parcel's zone (permitted use),

    the reference FAR being the ref_density_quantile of the pooled parcels'
    floor-area ratio in the same PLU zone label (zone type, then commune, where
    the label has fewer than min_zone_parcels): the stand-in for the density
    the zone permits, which open data do not give in structured form. What
    stands on the plot does not enter: a block and a house on identical plots
    of one zone get the same land. Non-residential plots above the plot-area
    cap stay out of the sharing (_large_sites): each takes the resulting land
    per unit of weight (the commune's where its IRIS shares none) × its whole
    effective area, uncapped, × site_use_factor (business land), as
    vacant_site_value values building-less land. Their own residual is not
    kept, so the commune's built land total is not either. (density_rule "max_own", the rule until
    2026-11-11, used max(own floor-area ratio, reference FAR), lending a plot
    built above its zone's density its own.) In a house-scale zone (reference
    FAR below surplus_max_ref_far), plot area beyond surplus_plot_multiple ×
    the zone's median plot counts at surplus_plot_weight: a large plot is not
    as many building plots (vacant house plots sell for far less than
    proportionally more as they grow); beyond subdivision_threshold_m2 it is
    a subdivision site and counts at development_net_share
    (_house_scale_area). In a denser zone the whole plot counts.
    In agricultural or natural zones (A, N), where the rest of a plot cannot
    be built on, only a yard of DRC_CURTILAGE_FACTOR × floor area counts, as
    for shed-type parcels. The building keeps its
    depreciated replacement cost (`building_cost`) and market value becomes
    land + building, so land may exceed the old floor-proportional market value:
    no land-share clip applies to these parcels.

    p: frame after land_value_residual, with building_cost (depreciated cost
    before the residual), lv_flag, land_value, parcel_area_m2, floor_area_m2,
    and optionally iris, zone_libelle, zone_typ, is_exempt_public (exempt
    parcels keep their values and stay out of the pools).
    params: SITE_VALUE keys (config.SITE_VALUE by default).

    Adds land_value_current, market_value_current and lv_flag_current
    (before re-sharing) and
    site_density (the density used); updates land_value, improvement_value,
    market_value, land_share, land_share_raw and lv_flag ('built_site_value',
    or 'built_large_site' for a large non-residential site).
    """
    from config import SITE_VALUE
    prm = {**SITE_VALUE, **(params or {})}
    theta = float(prm["density_elasticity"])
    q_ref = float(prm["ref_density_quantile"])
    q_cap = float(prm["plot_cap_quantile"])
    min_n = int(prm["min_zone_parcels"])
    k_sur = float(prm["surplus_plot_multiple"])
    w_sur = float(prm["surplus_plot_weight"])
    far_sur = float(prm["surplus_max_ref_far"])
    rule = prm.get("density_rule", "zone")
    if rule not in ("zone", "max_own"):
        raise ValueError(f"unknown density_rule {rule!r}")
    if not (0.0 <= theta <= 1.0 and 0.0 < q_ref < 1.0 and 0.5 <= q_cap <= 1.0
            and min_n >= 1 and k_sur >= 1.0 and 0.0 <= w_sur <= 1.0 and far_sur >= 0.0):
        raise ValueError(f"invalid SITE_VALUE parameters {prm}")

    out = p.copy()
    out["land_value_current"] = out["land_value"]
    out["market_value_current"] = out["market_value"]
    out["lv_flag_current"] = out["lv_flag"]
    out["site_density"] = np.nan
    area = pd.to_numeric(out["parcel_area_m2"], errors="coerce")
    floor = pd.to_numeric(out["floor_area_m2"], errors="coerce")
    cost = pd.to_numeric(out["building_cost"], errors="coerce")
    exempt = (out["is_exempt_public"].fillna(False).astype(bool)
              if "is_exempt_public" in out.columns
              else pd.Series(False, index=out.index))
    pool = (out["lv_flag"].isin(SITE_POOLED_FLAGS) & ~exempt
            & (area > 0) & (floor > 0) & cost.notna() & (cost >= 0))
    if not pool.any():
        return out

    sp = _site_pool(out, pool, prm)
    density, weight, group = sp["density"], sp["weight"], sp["group"]
    large = _large_sites(out, pool, sp, prm)
    residual, w = out.loc[pool, "land_value"], weight.where(~large, 0.0)
    shared = residual.where(~large, 0.0)
    w_sum = w.groupby(group).transform("sum")
    rate = (shared.groupby(group).transform("sum") / w_sum.where(w_sum > 0)
            ).fillna(float(shared.sum() / w.sum()))
    land = rate * weight
    if large.any():
        factor = (pd.to_numeric(out.loc[pool, "site_use_factor"], errors="coerce").fillna(1.0)
                  if "site_use_factor" in out.columns else 1.0)
        land = land.where(~large, rate * sp["weight_full"] * factor)
    out.loc[pool, "land_value"] = land
    out.loc[pool, "improvement_value"] = cost[pool]
    out.loc[pool, "market_value"] = land + cost[pool]
    share = land / (land + cost[pool]).replace(0, np.nan)
    out.loc[pool, "land_share"] = share
    out.loc[pool, "land_share_raw"] = share
    out.loc[pool, "lv_flag"] = np.where(large, "built_large_site", "built_site_value")
    out.loc[pool, "site_density"] = density
    return out


def _house_scale_area(plot: pd.Series, typical: pd.Series, k_sur: float, w_sur: float,
                      net: float, threshold: float | None) -> pd.Series:
    """Effective area of a plot in a house-scale zone, built or vacant (PR #85):
    in full up to k_sur × the zone's median plot; then at w_sur (garden ground,
    one house plot) up to the subdivision threshold; then at net (a developer's
    subdivision site, net of its access roads). Continuous in plot area.
    threshold None: the garden weight throughout (the rule before PR #85).

    Parameters
    ----------
    plot : plot areas, m²
    typical : the zone's median built plot for each row, m²
    k_sur, w_sur : surplus_plot_multiple, surplus_plot_weight
    net : development_net_share
    threshold : subdivision_threshold_m2, or None

    Returns
    -------
    pd.Series of effective areas, m².
    """
    front = np.minimum(plot, k_sur * typical)
    if threshold is None:
        return front + w_sur * (plot - front)
    top = np.maximum(float(threshold), k_sur * typical)
    garden = (np.minimum(plot, top) - front).clip(lower=0.0)
    return front + w_sur * garden + net * (plot - front - garden)


def _subdivision_band(plot: pd.Series, typical: pd.Series, k_sur: float,
                      threshold: float | None) -> pd.Series:
    """Gross area of a house-scale plot beyond the subdivision threshold (the
    band _house_scale_area counts net of roads), m²; 0 when threshold is None."""
    if threshold is None:
        return plot * 0.0
    return (plot - np.maximum(float(threshold), k_sur * typical)).clip(lower=0.0)


def _large_plot_params(prm: dict) -> tuple[float, float | None]:
    """development_net_share and subdivision_threshold_m2, validated."""
    net = float(prm["development_net_share"])
    if not 0.0 < net <= 1.0:
        raise ValueError(f"development_net_share must be in (0, 1], got {net}")
    t = prm.get("subdivision_threshold_m2")
    if t is not None:
        t = float(t)
        if not t > 0.0:
            raise ValueError(f"subdivision_threshold_m2 must be > 0 or None, got {t}")
    return net, t


def _site_pool(out: pd.DataFrame, pool: pd.Series, prm: dict) -> dict:
    """Weights of the pooled built parcels for the site-value sharing
    (site_value_land), and what vacant_site_value needs to weigh building-less
    plots on the same scale: the pooled plot areas, floor-area ratios and zone
    keys, and the plot-area cap."""
    theta = float(prm["density_elasticity"])
    q_ref = float(prm["ref_density_quantile"])
    min_n = int(prm["min_zone_parcels"])
    k_sur = float(prm["surplus_plot_multiple"])
    w_sur = float(prm["surplus_plot_weight"])
    far_sur = float(prm["surplus_max_ref_far"])
    rule = prm.get("density_rule", "zone")
    area = pd.to_numeric(out["parcel_area_m2"], errors="coerce")
    floor = pd.to_numeric(out["floor_area_m2"], errors="coerce")

    far = floor[pool] / area[pool]
    cap = float(area[pool].quantile(float(prm["plot_cap_quantile"])))
    whole = area[pool]
    plot = whole.clip(upper=cap)
    if "zone_typ" in out.columns:            # A/N: only the house's yard is building land
        from config import DRC_CURTILAGE_FACTOR
        rural = out.loc[pool, "zone_typ"].isin(["A", "N"])
        plot = plot.where(~rural, np.minimum(plot, DRC_CURTILAGE_FACTOR * floor[pool]))
        whole = whole.where(~rural, np.minimum(whole, DRC_CURTILAGE_FACTOR * floor[pool]))
        # ...so its density is measured on that yard, not on the fields around it
        far = far.where(~rural, floor[pool] / plot)
    zone_cols = [c for c in ("zone_typ", "zone_libelle") if c in out.columns]
    zones = [out.loc[pool, c].astype("object") for c in zone_cols]
    ref = _zone_quantile(far, zones, q_ref, min_n)
    typical_plot = _zone_quantile(plot, zones, 0.5, min_n)
    if rule == "zone":          # permitted use: the zone's density, not the plot's
        density = ref
        house_scale = ref < far_sur
    else:
        density = np.maximum(far, ref)
        house_scale = (far < ref) & (ref < far_sur)
    net, threshold = _large_plot_params(prm)
    eff = _house_scale_area(plot, typical_plot, k_sur, w_sur, net, threshold)
    weight = plot.where(~house_scale, eff) * density ** theta
    # the same without the plot-area cap, for large sites (_large_sites)
    eff_full = _house_scale_area(whole, typical_plot, k_sur, w_sur, net, threshold)
    weight_full = whole.where(~house_scale, eff_full) * density ** theta
    group = (out.loc[pool, "iris"].astype("object").fillna("_commune")
             if "iris" in out.columns else pd.Series("_commune", index=far.index))
    return {"density": density, "weight": weight, "weight_full": weight_full,
            "group": group, "far": far,
            "ref": ref, "plot": plot, "cap": cap, "zone_cols": zone_cols}


def _large_sites(out: pd.DataFrame, pool: pd.Series, sp: dict, prm: dict) -> pd.Series:
    """Built plots kept out of their IRIS's sharing (config.SITE_VALUE
    ["large_sites"]): non-residential and larger than the plot-area cap.

    Shared by weight, one of these would count as a plot at the cap and hand
    the rest of its land value to its neighbours. Its own residual is no better
    guide: a housing price per m² applied to a terminal or a hospital (0.1 to
    2.3 times the IRIS's rate, p10-p90 of 251 sites, 14 communes). Frames
    without a building_type have none."""
    rule = prm.get("large_sites", "rate")
    if rule not in ("rate", "pooled"):
        raise ValueError(f"unknown large_sites rule {rule!r}")
    if rule == "pooled" or "building_type" not in out.columns:
        return pd.Series(False, index=sp["weight"].index)
    kind = out.loc[pool, "building_type"]
    area = pd.to_numeric(out.loc[pool, "parcel_area_m2"], errors="coerce")
    return kind.notna() & kind.ne("residential") & (area > sp["cap"])


def _zone_lookup(values: pd.Series, zones: list, targets: list, q: float,
                 min_n: int) -> pd.Series:
    """_zone_quantile's rule read for other rows: the quantile q of the pooled
    `values` in each target row's zone (finest key of `zones`, coarse to fine,
    with at least min_n pooled rows; else the commune's). targets: the same
    keys for the rows to look up, aligned with each other."""
    idx = targets[0].index if targets else values.index
    out = pd.Series(float(values.quantile(q)), index=idx)
    for key, tkey in zip(zones, targets):
        known = key.dropna()
        n = known.value_counts()
        ok = n[n >= min_n].index
        by_zone = values[known.index][known.isin(ok)].groupby(known[known.isin(ok)]).quantile(q)
        hit = tkey.map(by_zone)
        out = out.mask(hit.notna(), hit)
    return out


VACANT_PRICED_FLAGS = frozenset({"constructible", "constructible_deferred"})


def _au_density(out: pd.DataFrame, pooled: pd.Series, au: pd.Series, sp: dict,
                q_ref: float, min_n: int) -> pd.Series:
    """Reference density for building-less parcels in AU zones (see
    vacant_site_value), first available of:
      1. the AU label's own reference density, when the label has min_n
         pooled built parcels;
      2. the median, over the built parcels in U zones of the same stated use
         in the parcel's IRIS (min_n of them at least), of each parcel's own
         zone reference density: a greenfield site is planned against the
         fabric next to it, not against the town centre. Reference densities,
         not realised ones, so the level matches steps 1 and 3 and does not
         jump when an IRIS crosses min_n (fresh-context review, PR #84);
      3. the median, over the commune's U labels of the same stated use with
         min_n pooled parcels, of each label's reference density;
      4. the median over all such U labels, whatever their use; else the
         commune's q_ref density.

    Parameters
    ----------
    out : parcel frame (zone_typ required; zone_libelle, iris, zone_destdomi,
        zone_libelong used when present)
    pooled : boolean mask of the built parcels in the site-value pool
    au : boolean Series, indexed on the building-less parcels, True for AU
    sp : the _site_pool dict (far, ref indexed on the pooled rows)

    Returns
    -------
    pd.Series of reference densities indexed on the AU parcels.
    """
    import land_use
    idx = au[au].index
    far, ref = sp["far"], sp["ref"]
    rows = far.index

    def col(name, at):
        return (out.loc[at, name].astype("object") if name in out.columns
                else pd.Series(None, index=at, dtype="object"))

    def use_of(at):
        return land_use.zone_use(
            out.loc[at, "zone_typ"].astype("object").fillna(""),
            out.loc[at, "zone_destdomi"] if "zone_destdomi" in out.columns else None,
            out.loc[at, "zone_libelong"] if "zone_libelong" in out.columns else None,
        ).fillna(land_use.HOUSING).replace({land_use.OPEN_SPACE: land_use.HOUSING})

    lab = col("zone_libelle", rows)
    is_u = out.loc[rows, "zone_typ"].astype("object").fillna("").astype(str) \
        .str.upper().str.startswith("U")
    use = use_of(rows)
    commune = float(far.quantile(q_ref))

    # labels with min_n pooled parcels: reference density, dominant type and use
    counts = lab.value_counts()
    big = lab.isin(counts[counts >= min_n].index)
    ref_by_label = far[big].groupby(lab[big]).quantile(q_ref)
    label_is_u = is_u[big].groupby(lab[big]).agg(lambda x: x.mode().iloc[0])
    label_use = use[big].groupby(lab[big]).agg(lambda x: x.mode().iloc[0])
    u_labels = label_is_u[label_is_u].index
    all_u = float(ref_by_label[u_labels].median()) if len(u_labels) else commune
    by_use = ref_by_label[u_labels].groupby(label_use[u_labels]).median()

    target_use = use_of(idx)
    density = col("zone_libelle", idx).map(ref_by_label)                    # step 1
    if "iris" in out.columns:                                               # step 2
        iris = out.loc[rows, "iris"]
        ok = is_u & iris.notna()
        key = iris[ok].astype(str) + "|" + use[ok].astype(str)
        n = key.value_counts()
        key = key[key.isin(n[n >= min_n].index)]
        ref_iris = ref.loc[key.index].groupby(key).median()
        t_iris = out.loc[idx, "iris"]
        tkey = (t_iris.astype(str) + "|" + target_use.astype(str)).where(t_iris.notna())
        density = density.fillna(tkey.map(ref_iris))
    density = density.fillna(target_use.map(by_use))                       # step 3
    return density.fillna(all_u).astype(float)                              # step 4


def vacant_site_value(p: pd.DataFrame, params: dict | None = None) -> pd.DataFrame:
    """
    Building-less urban land valued as the land under buildings is: run after
    site_value_land, each building-less plot inside the reform takes its
    IRIS's land per unit of weight (the commune's where the IRIS has no pooled
    built parcel) times its own weight,

        effective plot area × density ** density_elasticity × vacant_price_factor,

    with the density of site_value_land read for its PLU zone label (then zone
    type, then commune; AU zones: see _au_density). The built plots' area cap
    (estates and copropriété parks attached to a building) does not apply: a
    large building-less site is development land. It takes the effective area
    of a built plot of the same zone
    (_house_scale_area in house-scale zones: garden weight from
    surplus_plot_multiple × the zone's median plot up to
    subdivision_threshold_m2, development_net_share beyond; the whole plot in
    denser zones), so building on a plot does not change its land value below
    the plot cap that built plots alone carry. An AU site counts as U land of
    its density and size × development_net_share, roads deducted once.
    A plot smaller than vacant_sliver_fraction × its zone's median built plot
    counts at surplus_plot_weight: a strip or leftover corner cannot carry a
    building on its own. vacant_price_factor (run_commune.classify_and_price_land) is the
    business-land ratio for business zones and sites and the AU strict
    discount; missing means 1.

    Before this rule, building-less land was priced at the commune's (or grid
    cell's) median building-plot sale, the same €/m² for a housing plot, a
    private park and a port estate. That price is kept in land_value_current
    for comparison.

    p: frame after site_value_land. Only parcels flagged constructible /
    constructible_deferred, with no floor area, not exempt, are revalued;
    lv_flag becomes 'vacant_site_value'. With no pooled built parcel at all the
    frame is returned unchanged.
    """
    from config import SITE_VALUE
    prm = {**SITE_VALUE, **(params or {})}
    theta = float(prm["density_elasticity"])
    q_ref = float(prm["ref_density_quantile"])
    min_n = int(prm["min_zone_parcels"])
    k_sur = float(prm["surplus_plot_multiple"])
    far_sur = float(prm["surplus_max_ref_far"])
    w_sur = float(prm["surplus_plot_weight"])
    frac = float(prm["vacant_sliver_fraction"])
    if not 0.0 <= frac <= 1.0:
        raise ValueError(f"vacant_sliver_fraction must be in [0, 1], got {frac}")

    out = p.copy()
    area = pd.to_numeric(out["parcel_area_m2"], errors="coerce")
    floor = pd.to_numeric(out["floor_area_m2"], errors="coerce").fillna(0.0)
    exempt = (out["is_exempt_public"].fillna(False).astype(bool)
              if "is_exempt_public" in out.columns
              else pd.Series(False, index=out.index))
    valued = out["lv_flag"].isin(SITE_VALUED_FLAGS)     # sets densities and typical plots
    vacant = (out["lv_flag"].isin(VACANT_PRICED_FLAGS) & (floor <= 0)
              & ~exempt & (area > 0))
    # the rate comes from the shared land alone, not from large sites
    shared = out.index[out["lv_flag"].eq("built_site_value")]
    if not len(shared) or not vacant.any():
        return out
    sp = _site_pool(out, valued, prm)
    land_s, weight_s, group_s = out.loc[shared, "land_value"], sp["weight"][shared], sp["group"][shared]
    lam_g = land_s.groupby(group_s).sum() / weight_s.groupby(group_s).sum()
    lam_commune = float(land_s.sum() / weight_s.sum())

    pooled_zones = [out.loc[valued, c].astype("object") for c in sp["zone_cols"]]
    target_zones = [out.loc[vacant, c].astype("object") for c in sp["zone_cols"]]
    if target_zones:
        density = _zone_lookup(sp["far"], pooled_zones, target_zones, q_ref, min_n)
        typical = _zone_lookup(sp["plot"], pooled_zones, target_zones, 0.5, min_n)
    else:
        density = pd.Series(float(sp["far"].quantile(q_ref)), index=out.index[vacant])
        typical = pd.Series(float(sp["plot"].median()), index=out.index[vacant])
    net, threshold = _large_plot_params(prm)
    a = area[vacant]
    plot = a       # no plot cap: a large vacant site is development land
    sliver = a < frac * typical

    # To-be-urbanised zones (AU…): greenfield development sites. Few built
    # parcels stand in them, so their zone label rarely has min_n pooled
    # parcels and the lookup above fell back to the zone type or the commune,
    # i.e. to the dense urban fabric (review of PR #83, La Rochelle, Sète). An
    # AU parcel takes the density _au_density gives (its label's, else its
    # IRIS's same-use U fabric, else the commune's same-use U labels).
    zt = (out.loc[vacant, "zone_typ"].astype("object").fillna("")
          if "zone_typ" in out.columns else pd.Series("", index=a.index))
    au = zt.astype(str).str.upper().str.startswith("AU")
    if au.any():
        density.loc[au] = _au_density(out, valued, au, sp, q_ref, min_n)

    # Effective area: the rule of built plots of the same zone (_site_pool),
    # so building on a plot never changes its land value. House-scale zones:
    # in full up to surplus_plot_multiple × the zone's median plot, garden
    # weight up to subdivision_threshold_m2, development_net_share beyond
    # (_house_scale_area; until PR #85 the garden weight went on for ever, so
    # a 2 ha site was worth about a third of the same land split into plots).
    # Denser zones: a large plot carries one large building from the street it
    # fronts and keeps its whole area. A strip (sliver) counts at
    # surplus_plot_weight. An AU site (greenfield, no frontage) is valued as
    # U land of its density and size, net of roads on all of it, strip or not
    # (0.25 × 0.75 for an AU strip), so AU land never comes out dearer than U
    # land of the same IRIS, use, density and size. Roads are deducted once:
    # the subdivision band of a house-scale site is already net of them.
    house_scale = density < far_sur
    eff = plot.where(~house_scale,
                     _house_scale_area(plot, typical, k_sur, w_sur, net, threshold))
    eff = eff.where(~sliver, plot * w_sur)
    dev = (net * _subdivision_band(plot, typical, k_sur, threshold)
           ).where(house_scale & ~sliver, 0.0)
    eff = eff.mask(au, net * (eff - dev) + dev)
    factor = (pd.to_numeric(out.loc[vacant, "vacant_price_factor"], errors="coerce").fillna(1.0)
              if "vacant_price_factor" in out.columns else 1.0)
    grp = (out.loc[vacant, "iris"].astype("object").fillna("_commune")
           if "iris" in out.columns else pd.Series("_commune", index=a.index))
    lam = grp.map(lam_g).fillna(lam_commune)
    land = lam * eff * density ** theta * factor

    out.loc[vacant, "land_value"] = land
    out.loc[vacant, "improvement_value"] = 0.0
    out.loc[vacant, "market_value"] = land
    for c in ("land_share", "land_share_raw"):
        if c in out.columns:
            out.loc[vacant, c] = 1.0
    out.loc[vacant, "lv_flag"] = "vacant_site_value"
    out.loc[vacant, "site_density"] = density
    out["vacant_sliver"] = False
    out.loc[vacant, "vacant_sliver"] = sliver
    out["vacant_au"] = False
    out.loc[vacant, "vacant_au"] = au
    return out


def sensitivity_band(p: pd.DataFrame, cfg, shifts=(-0.10, 0.0, +0.10)):
    """Re-split market value at land_share +/- shift -> dict of variants
    for the published sensitivity band.

    The re-split applies only to parcels whose *unshifted* land share lies
    inside the re-split bounds [0.05, 0.95]; anything outside (pure vacant
    land at share 1.0, degenerate shares) is left untouched in every
    variant. The central (shift 0) variant therefore reproduces the input
    exactly — it must never invent improvements on vacant land.
    """
    lo, hi = 0.05, 0.95
    in_scope = p["land_share"].between(lo, hi)
    variants = {}
    for s in shifts:
        v = p.copy()
        shifted = (v["land_share"] + s).clip(lo, hi) * v["market_value"]
        v.loc[in_scope, "land_value"] = shifted[in_scope]
        v.loc[in_scope, "improvement_value"] = (
            v["market_value"] - v["land_value"])[in_scope]
        variants[f"land_share{s:+.0%}"] = v
    return variants


# ------------------------------------------------------------------ #
# 4. Current tax: REI total distributed via VLC proxy
# ------------------------------------------------------------------ #

BUCKETS = ("industrial", "professional", "housing")


def baseline_floor(buildings: pd.DataFrame) -> pd.DataFrame:
    """
    Floor area per parcel by current-tax group, for the calibrated baseline.

      industrial    BD TOPO usage 'Industriel' (factories, sheds, workshops)
      professional  other non-residential uses (Commercial et services,
                    Sportif) and the ground floor of residential buildings
                    whose secondary use is commercial (shops below flats)
      housing       the rest (dwellings, annexes, unclassified)

    buildings: idpar, footprint_m2, n_levels (missing counts imputed with
    impute_levels), usage, usage_2. Returns idpar + floor_<bucket> columns.
    Total floor equals improvement_value's floor_area_m2 per parcel.
    """
    b = buildings
    levels = pd.to_numeric(b["n_levels"], errors="coerce")
    missing = levels.isna() | (levels <= 0)
    if missing.any():          # same storey rule as improvement_value
        levels = levels.mask(missing, impute_levels(b.loc[missing]))
    floor = pd.to_numeric(b["footprint_m2"], errors="coerce").fillna(0.0) * levels
    usage = b["usage"] if "usage" in b.columns else pd.Series(None, index=b.index)
    usage2 = b["usage_2"] if "usage_2" in b.columns else pd.Series(None, index=b.index)
    ind = usage.eq("Industriel").to_numpy(dtype=bool)
    pro = usage.isin(["Commercial et services", "Sportif"]).to_numpy(dtype=bool)
    shop_below = (~ind & ~pro & usage2.eq("Commercial et services").to_numpy(dtype=bool))
    ground = np.minimum(pd.to_numeric(b["footprint_m2"], errors="coerce").fillna(0.0), floor)
    f_ind = np.where(ind, floor, 0.0)
    f_pro = np.where(pro, floor, 0.0) + np.where(shop_below, ground, 0.0)
    f_hou = floor - f_ind - f_pro
    out = pd.DataFrame({"idpar": b["idpar"].values, "floor_industrial": f_ind,
                        "floor_professional": f_pro, "floor_housing": f_hou})
    return out.groupby("idpar", as_index=False).sum()


def calibrated_weights(floor: dict, targets: dict, max_ratio: float) -> tuple:
    """
    Per-m² weight of each current-tax group so that its share of the produit
    matches `targets` ({'industrial': s_i, 'professional': s_p}; housing
    takes the rest), within these rules:
      * a group with a target but no floor area, or whose per-m² weight would
        fall below the professional one (warehouses taxed as professional
        premises, not as plants), is merged into the professional group;
      * the professional group likewise merges into housing if it has no
        floor area;
      * no group pays more than max_ratio × housing per m².
    floor: {bucket: m²} over taxable built parcels. Returns ({bucket: weight},
    note) with housing weight 1.
    """
    s = {"industrial": float(targets["industrial"]),
         "professional": float(targets["professional"])}
    if not all(np.isfinite(v) and 0 <= v <= 1 for v in s.values()):
        return {k: 1.0 for k in BUCKETS}, f"invalid targets {s}: floor-area baseline"
    if not all(np.isfinite(float(floor.get(k, 0.0))) for k in BUCKETS):
        return {k: 1.0 for k in BUCKETS}, "non-finite floor: floor-area baseline"
    s["housing"] = 1.0 - s["industrial"] - s["professional"]
    f = {k: float(floor.get(k, 0.0)) for k in BUCKETS}
    notes = []
    if s["housing"] <= 0 or f["housing"] <= 0:
        return {k: 1.0 for k in BUCKETS}, "no housing share: floor-area baseline"

    def per_m2(k):
        return s[k] / f[k] if f[k] > 0 else None

    merged = {k: k for k in BUCKETS}
    if f["professional"] <= 0 and s["professional"] > 0:
        s["housing"] += s["professional"]; s["professional"] = 0.0
        notes.append("no professional floor: share to housing")
    wi, wp = per_m2("industrial"), per_m2("professional")
    if s["industrial"] > 0 and (wi is None or (wp is not None and wi < wp)):
        s["professional"] += s["industrial"]; s["industrial"] = 0.0
        f["professional"] += f["industrial"]; merged["industrial"] = "professional"
        notes.append("industrial merged into professional")
    if f["professional"] <= 0 and s["professional"] > 0:   # merged but still empty
        s["housing"] += s["professional"]; s["professional"] = 0.0
        merged["industrial"] = merged["professional"] = "housing"
        notes.append("no non-residential floor: share to housing")
    wh = s["housing"] / f["housing"]
    w = {"housing": 1.0}
    for k in ("industrial", "professional"):
        raw = (s[k] / f[k] / wh) if (f[k] > 0 and s[k] > 0) else None
        if raw is not None and raw > max_ratio:
            notes.append(f"{k} weight capped at {max_ratio:g} (target {raw:.1f})")
            raw = max_ratio
        w[k] = raw
    # unassigned groups take the weight of the group they merged into
    for k in ("industrial", "professional"):
        if w[k] is None:
            w[k] = w[merged[k]] if w.get(merged[k]) is not None else 1.0
    return w, "; ".join(notes) or "calibrated"


def current_tax(p: pd.DataFrame, commune_tfpb_produit: float,
                vlc_proxy_cols=("floor_area_m2",),
                category_weights: dict | None = None,
                category_col: str = "category_fr",
                exempt_col: str | None = "is_exempt_public",
                bucket_weights: dict | None = None,
                housing_factor_col: str | None = "hlm_tax_factor") -> pd.DataFrame:
    """Distribute the commune's foncier-bâti (FB) produit across parcels.

    THE honestly-flagged weak link (replaced by Fichiers-Fonciers parcel VLC when
    access lands). The exact REI produit is shared out by a VLC proxy, so the
    aggregate is right by construction and only the distribution is approximate.

    Two deliberate design choices (France-context reviewed):

    * **Built parcels only.** TFPB is a tax on *built* property; unbuilt land pays
      the separate, much smaller TFPNB, which is **not** in our FB target. So
      parcels with no building footprint bear **zero** current tax — they go from
      ~0 today to a positive LVT bill (the under-used-land incentive made literal).
      (The old code mistakenly gave them a ``0.002 × parcel_area`` share, which
      manufactured a baseline over-charge on rural land.)

    * **Proxy = floor area, no market-value tilt.** Size is the dominant VLC
      driver. We do *not* tilt toward the hedonic market value: the 1970 VLC is
      famously regressive vs market (central old stock under-assessed, peripheral
      over-assessed), so a value tilt would *worsen* fidelity to the current
      system. ``category_weights`` (e.g. weighting professionnel m² above housing
      m², post-2017 revision) is offered only as a labelled **sensitivity**.

    * **Calibrated by tax group** when ``bucket_weights`` is given (from
      ``calibrated_weights``): floor_industrial / floor_professional /
      floor_housing columns are weighted so each group's share of the produit
      matches the commune's official REI split (industrial establishments,
      professional premises, housing + other). This is the published baseline;
      plain floor area remains the fallback when the REI lines are missing.

    * **Social housing exemptions** (``housing_factor_col``, from
      social_housing.parcel_social): the weight of a parcel's housing floor is
      multiplied by its factor (0 where every dwelling is exempt, 0.7 where all
      are abated in a QPV), so the housing group's produit falls on taxable
      floor only, as in the REI. On the plain floor-area baseline, which has no
      housing floor of its own, the factor applies to the whole parcel.
    """
    out = p.copy()
    w = out[list(vlc_proxy_cols)].prod(axis=1).fillna(0.0).clip(lower=0)
    if "floor_area_m2" in out.columns:        # enforce built-only
        w = w.where(out["floor_area_m2"].fillna(0) > 0, 0.0)
    if exempt_col and exempt_col in out.columns:   # exempt today: bears no FB
        w = w.where(~out[exempt_col].fillna(False).astype(bool), 0.0)
    if category_weights and category_col in out.columns:   # sensitivity only
        w = w * out[category_col].map(category_weights).fillna(1.0)
    hf = None
    if housing_factor_col and housing_factor_col in out.columns:
        hf = pd.to_numeric(out[housing_factor_col], errors="coerce").fillna(1.0)
        if not ((hf >= 0) & (hf <= 1)).all():
            raise ValueError(f"{housing_factor_col} must lie in [0, 1]")
    if bucket_weights:      # calibrated baseline: weighted floor by tax group
        bad = {k: v for k, v in bucket_weights.items()
               if not (np.isfinite(float(v)) and float(v) > 0)}
        if bad or set(bucket_weights) != set(BUCKETS):
            raise ValueError(f"bucket weights must be finite and positive for "
                             f"{BUCKETS}, got {bucket_weights}")
        cols = [f"floor_{k}" for k in BUCKETS]
        if all(c in out.columns for c in cols):
            wf = sum(out[f"floor_{k}"].fillna(0.0) * float(bucket_weights[k])
                     for k in BUCKETS)
            taxed = wf
            if hf is not None:      # exempt / abated social housing floor
                taxed = wf - out["floor_housing"].fillna(0.0) * float(
                    bucket_weights["housing"]) * (1.0 - hf)
            # parcels with a building but no grouped floor keep plain floor area
            w = w.where(wf <= 0, taxed.clip(lower=0.0).where(w > 0, 0.0))
            if hf is not None:
                w = w.where(wf > 0, w * hf)
            hf = None
    if hf is not None:              # plain floor area: the factor on the whole parcel
        w = w * hf
    total = w.sum()
    if commune_tfpb_produit > 0 and not (np.isfinite(total) and total > 0):
        raise ValueError(f"current-tax weights sum to {total}: cannot share the produit")
    out["current_tax"] = (commune_tfpb_produit * w / total) if total > 0 else 0.0
    return out


def _price_index(p: pd.DataFrame, elasticity: float) -> pd.Series:
    """(hedonic housing price per m²)^elasticity, the relative rental value
    of a parcel's housing floor.

    The price is the hedonic surface's €/m² at the parcel's location
    (`eur_m2`, set by market_value), not market value ÷ floor area: after the
    site-value step market value is land + building, and a parcel valued at
    replacement cost carries its whole plot's land, so a 1 m² shed on a large
    plot would look like the dearest housing in town (independent review,
    2026-11-12). Frames without `eur_m2` (synthetic tests) fall back to market
    value ÷ floor. A parcel with no usable price takes the median over parcels
    with housing floor, so a gap in the surface never zeroes its tax."""
    if "eur_m2" in p.columns:
        ppm2 = pd.to_numeric(p["eur_m2"], errors="coerce")
    else:
        floor = pd.to_numeric(p["floor_area_m2"], errors="coerce").fillna(0.0)
        ppm2 = pd.to_numeric(p["market_value"], errors="coerce") / floor.where(floor > 0)
    ppm2 = ppm2.where(np.isfinite(ppm2) & (ppm2 > 0))
    housing = (pd.to_numeric(p["floor_housing"], errors="coerce").fillna(0) > 0
               if "floor_housing" in p.columns else pd.Series(True, index=p.index))
    ref = ppm2[housing] if ppm2[housing].notna().any() else ppm2
    med = float(ref.median()) if ref.notna().any() else 1.0
    return ppm2.fillna(med) ** float(elasticity)


def revalued_tax(p: pd.DataFrame, commune_tfpb_produit: float,
                 elasticity: float,
                 bucket_weights: dict | None = None,
                 exempt_col: str | None = "is_exempt_public",
                 housing_factor_col: str | None = "hlm_tax_factor") -> pd.Series:
    """Today's built tax with the housing base brought to market values: the
    first step of the decomposition (METHODOLOGY §3.6), a stand-in for the
    pending revision of housing rental values (RVLLH), not a model of it.

    Only the housing group's amount moves; the industrial and professional
    groups keep today's shares (professional premises were revised in 2017,
    and the RVLLH keeps each group's share through neutralisation). Within
    housing, each parcel's weight becomes

        taxable housing floor × (market value per m²)^elasticity

    instead of taxable housing floor alone. Elasticity below 1 because rents
    rise less than prices from one district to the next (lower yields where
    prices are high): a rental value is not a capital value. Exemptions and
    abatements stay as today (``housing_factor_col``), since a revaluation
    does not change who is exempt.

    Parcels with a building but no grouped floor keep their share unchanged.
    On the plain floor-area baseline (no REI split) there are no groups, so
    the whole built tax is re-weighted the same way. Returns the built tax
    per parcel; it sums to ``commune_tfpb_produit``.
    """
    if not (np.isfinite(elasticity) and 0 <= elasticity <= 1):
        raise ValueError(f"revaluation elasticity must lie in [0, 1], got {elasticity}")
    floor = pd.to_numeric(p["floor_area_m2"], errors="coerce").fillna(0.0).clip(lower=0)
    built = floor > 0
    if exempt_col and exempt_col in p.columns:
        built &= ~p[exempt_col].fillna(False).astype(bool)
    hf = pd.Series(1.0, index=p.index)
    if housing_factor_col and housing_factor_col in p.columns:
        hf = pd.to_numeric(p[housing_factor_col], errors="coerce").fillna(1.0)
        if not ((hf >= 0) & (hf <= 1)).all():
            raise ValueError(f"{housing_factor_col} must lie in [0, 1]")
    price = _price_index(p, elasticity)
    cols = [f"floor_{k}" for k in BUCKETS]
    zero = pd.Series(0.0, index=p.index)
    if bucket_weights:      # the same checks as current_tax
        bad = {k: v for k, v in bucket_weights.items()
               if not (np.isfinite(float(v)) and float(v) > 0)}
        if bad or set(bucket_weights) != set(BUCKETS):
            raise ValueError(f"bucket weights must be finite and positive for "
                             f"{BUCKETS}, got {bucket_weights}")
    if bucket_weights and all(c in p.columns for c in cols):
        f = {k: pd.to_numeric(p[f"floor_{k}"], errors="coerce").fillna(0.0) for k in BUCKETS}
        if any((v < 0).any() for v in f.values()):
            raise ValueError("revalued tax: negative floor area in a tax group")
        wf = sum(f[k] * float(bucket_weights[k]) for k in BUCKETS)
        grouped = built & (wf > 0)
        fixed = ((f["industrial"] * float(bucket_weights["industrial"])
                  + f["professional"] * float(bucket_weights["professional"]))
                 .where(grouped, floor * hf).where(built, 0.0))
        housing = (f["housing"] * float(bucket_weights["housing"]) * hf).where(grouped, 0.0)
        new_housing = (f["housing"] * hf * price).where(grouped, 0.0)
    else:
        fixed, housing = zero, (floor * hf).where(built, 0.0)
        new_housing = (floor * hf * price).where(built, 0.0)
    total = float(fixed.sum() + housing.sum())
    if commune_tfpb_produit <= 0:
        return zero
    if not (np.isfinite(total) and total > 0):
        raise ValueError(f"revalued-tax weights sum to {total}: cannot share the produit")
    h_amount = commune_tfpb_produit * float(housing.sum()) / total
    out = commune_tfpb_produit * fixed / total
    if h_amount > 0:
        nh = float(new_housing.sum())
        if not (np.isfinite(nh) and nh > 0):
            raise ValueError("revalued housing weights do not sum to a positive amount")
        out = out + h_amount * new_housing / nh
    if not (np.isfinite(out).all() and (out >= 0).all()):
        raise ValueError("revalued tax: non-finite or negative share")
    return out



# Gardens attached to a house are part of the built property up to five ares
# (BOFiP BOI-IF-TFB-10-10-40, « dépendance indispensable et immédiate »);
# beyond, the ground is unbuilt amenity land (cadastral group 11), which pays
# the TFPNB and the TAFNB like a building plot. The rule is for houses: the
# courtyards, gardens and parks of collective buildings are dependences.
GARDEN_ALLOWANCE_M2 = 500.0
GARDEN_CATEGORIES = ("maison",)
RURAL_ZONE_TYPES = ("A", "N")


def unbuilt_tax(p: pd.DataFrame, amount: float, in_reform: pd.Series,
                footprint: pd.Series | None = None) -> pd.Series:
    """
    Today's tax on non-agricultural unbuilt land (the TFPNB share and the
    TAFNB that the reform replaces, ingest.fetch_rei_unbuilt_replaced),
    shared by area over the ground that pays it:

      * building-less parcels inside the reform (`in_reform`: not excluded
        farmland, not exempt public property): their whole area;
      * houses outside zones A and N: their open ground beyond
        GARDEN_ALLOWANCE_M2 (parcel area − building footprint − the
        allowance), the amenity land of large gardens.

    The cadastral values behind this tax (1961 tariffs per nature and class)
    are not open data, so the same weight per m² applies everywhere in the
    commune: a parcel's figure is a commune average, not its bill.

    p: parcel_area_m2, floor_area_m2 and, optionally, category_fr and zone_typ.
    footprint: building footprint per parcel, aligned on p (missing: 0).
    Returns a Series aligned on p, summing to `amount`, or all zeros when the
    amount is 0 or no ground can carry it.
    """
    zero = pd.Series(0.0, index=p.index)
    amount = float(amount or 0.0)
    if not np.isfinite(amount) or amount < 0:
        raise ValueError(f"unbuilt-land tax to share must be a finite amount >= 0, got {amount}")
    if amount == 0:
        return zero
    area = pd.to_numeric(p["parcel_area_m2"], errors="coerce").fillna(0.0).clip(lower=0.0)
    if not np.isfinite(area).all():
        raise ValueError("unbuilt-land tax: non-finite parcel area")
    built = pd.to_numeric(p["floor_area_m2"], errors="coerce").fillna(0.0) > 0
    inside = pd.Series(np.asarray(in_reform, dtype=bool), index=p.index)
    w = area.where(~built & inside, 0.0)
    if "category_fr" in p.columns:
        fp = (pd.to_numeric(footprint, errors="coerce").reindex(p.index).fillna(0.0)
              if footprint is not None else zero)
        garden = (area - fp.clip(lower=0.0) - GARDEN_ALLOWANCE_M2).clip(lower=0.0)
        eligible = built & inside & p["category_fr"].isin(GARDEN_CATEGORIES)
        if "zone_typ" in p.columns:        # in A/N the surplus ground is farmland
            eligible &= ~p["zone_typ"].isin(RURAL_ZONE_TYPES)
        w = w + garden.where(eligible, 0.0)
    total = float(w.sum())
    if not (np.isfinite(total) and total > 0):
        return zero
    return amount * w / total
