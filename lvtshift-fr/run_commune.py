"""Real-commune driver: open-data ingest -> LVTShift solver -> CSV + charts.

Usage:
    python run_commune.py cahors
    python run_commune.py villeurbanne --layers Commune   # commune share only

This is the real-data analogue of test_synthetic.py: it fetches the open sources
(cadastre, DVF, BD TOPO buildings, GPU zoning, REI, IRIS contours, Filosofi),
shapes them into the contract estimate.py/run_pipeline.run expect, then calls
the *real* LVTShift solver. Output: the standard CSV plus euro charts — category
impact, the +/-10 % share, the tax-change distribution, and the income-quintile
(distributional) charts.

Honest caveats baked in here (see README 'Limites connues'):
  * `cell` is a 400 m grid square, a transparent spatial fixed effect for the
    hedonic — NOT an administrative geography (income uses the real IRIS code).
  * Non-residential parcels borrow the residential EUR/m2 surface (flagged);
    professionnels need a separate strata before publication.
  * The current-tax baseline (floor-area VLC proxy) is the load-bearing weak
    link for the *starting* bill — read the change by category/quintile.
"""

import argparse

import geopandas as gpd
import numpy as np
import pandas as pd

import exemptions
import estimate
import ingest
import run_pipeline as rp
import social_housing
from config import (COMMUNES, AG_EUR_M2_BY_DEP, EPTB_EUR_M2_FALLBACK, LAND_MODEL)
import land_use
from ingest import CRS_METRIC, CRS_WGS84

GRID_M = 400  # spatial fixed-effect cell size (metres) for the hedonic

# BD TOPO usage_1 -> French property category (non-residential cases).
# Résidentiel / Indifférencié are split by dwelling count in _residential_cat.
USAGE_MAP = {
    "Commercial et services": "commerce",
    "Industriel": "industriel",
    "Agricole": "dependance",
    "Annexe": "dependance",
    "Religieux": "dependance",
    "Sportif": "dependance",
}


# Largest parcel floor area (BD TOPO footprint × storeys, gross) still read as
# one house: ≈ 300 m² habitable at the measured 0.61 habitable ÷ BD TOPO ratio
# for houses. Larger buildings with one recorded dwelling or none were 20 % of
# Paris "houses" and 80 % of the category's tax before this bound.
MAISON_MAX_FLOOR_M2 = 500.0


def _residential_cat(n_dwellings, n_levels, floor_m2) -> str:
    """maison / appartement / immeuble_collectif / dependance for a parcel whose
    dominant building is residential or of undifferentiated use.

    n_dwellings: BD TOPO nombre_de_logements, area-shared across parcels (NaN
    when the building is unmatched to the fichiers fonciers). floor_m2: the
    parcel's gross floor area, storeys imputed where BD TOPO has none.
      * a recorded 0: the tax files hold no dwelling in it -> dependance;
      * no count: a building above 2 storeys or MAISON_MAX_FLOOR_M2 is flats,
        sized at the households sidecar's m² per dwelling; otherwise a house;
      * at most one dwelling: a house, unless the building is larger than any
        house (-> dependance: offices, mixed use or an unreliable count);
      * otherwise by count: 2–4 appartement, 5+ immeuble_collectif.
    """
    floor = float(floor_m2) if pd.notna(floor_m2) else 0.0
    large = floor > MAISON_MAX_FLOOR_M2
    if pd.isna(n_dwellings):
        if not large and not (pd.notna(n_levels) and n_levels >= 3):
            return "maison"
        n_dwellings = max(1.0, round(floor / rp.GROSS_M2_PER_DWELLING))
        if n_dwellings <= 1:
            return "maison"
    elif n_dwellings == 0:
        return "dependance"
    if n_dwellings <= 1:
        return "dependance" if large else "maison"
    if n_dwellings <= 4:
        return "appartement"
    return "immeuble_collectif"


def derive_parcel_category(buildings: pd.DataFrame) -> pd.Series:
    """One category_fr per parcel, from its dominant (largest-floor) building."""
    b = buildings.copy()
    levels = pd.to_numeric(b["n_levels"], errors="coerce")
    missing = levels.isna() | (levels <= 0)
    if missing.any():            # same storey rule as improvement_value
        levels = levels.mask(missing, estimate.impute_levels(b.loc[missing]))
    b["levels"] = levels
    b["floor"] = pd.to_numeric(b["footprint_m2"], errors="coerce").fillna(0.0) * levels
    dom = b.sort_values("floor").groupby("idpar").tail(1).set_index("idpar")
    # min_count=1: a parcel with no count stays NaN rather than summing to 0
    dwellings = b.groupby("idpar")["n_dwellings"].sum(min_count=1)
    floor = b.groupby("idpar")["floor"].sum()

    cats = {}
    for idpar, row in dom.iterrows():
        u = row["usage"]
        if pd.isna(u) or u in ("Résidentiel", "Indifférencié"):
            cats[idpar] = _residential_cat(dwellings.get(idpar), row["levels"],
                                           floor.get(idpar))
        else:
            cats[idpar] = USAGE_MAP.get(u, "dependance")
    return pd.Series(cats, name="category_fr")


def _grid_cell(xs, ys) -> list:
    return [f"{int(x // GRID_M)}_{int(y // GRID_M)}" for x, y in zip(xs, ys)]


def classify_and_price_land(cfg, parcels, buildings, tab, deflator=None,
                            land_use_shares=None):
    """Add land_type + per-parcel land prices (classify-then-price).

    - land_type from GPU zoning (U/AU->constructible, A->agricultural,
      N->natural) for building-less parcels; parcels with a building are 'built'.
    - inside U/AU, a building-less parcel's use (land_use.vacant_use) from the
      plan's stated use and BD TOPO's land cover (land_use_shares, from
      ingest.fetch_land_use_shares; None reads the plan alone): open space
      (parks, cemeteries, sports grounds, water) becomes 'open_space', valued at
      the natural-land price but kept inside the reform; business land keeps
      'constructible' with vacant_price_factor = cfg.activity_land_ratio.
    - constructible_eur_m2: DVF terrain-à-bâtir median by grid cell (shrunk to
      the commune median; EPTB national fallback when comparables are thin),
      discounted for AU 'fermée/stricte' zones.
    - ag_eur_m2: SAFER départemental agricultural/natural €/m².
    """
    import geopandas as gpd
    parcels = parcels.copy()

    # --- zoning -> land_type ---
    if "zone_typ" not in parcels.columns:      # prepare() normally fetched it
        zoning = ingest.fetch_parcel_zoning(cfg, parcels)
        parcels = parcels.merge(zoning, on="idpar", how="left")
    z = parcels["zone_typ"].astype("object")
    has_bld = parcels["idpar"].isin(buildings["idpar"])
    constructible = z.isin(["U", "AUc", "AU", "AUs"])
    deferred = z.isin(["AU", "AUs"])           # AU fermée/stricte
    parcels["land_type"] = np.select(
        [has_bld, constructible & deferred, constructible, z.eq("A"), z.eq("N")],
        ["built", "constructible_deferred", "constructible", "agricultural", "natural"],
        default="unknown")  # no GPU coverage -> priced as agricultural (conservative)

    # --- agricultural €/m² (SAFER, by département, A vs N) ---
    a_rate, n_rate = AG_EUR_M2_BY_DEP.get(
        cfg.departement, AG_EUR_M2_BY_DEP["_default"])
    parcels["ag_eur_m2"] = np.where(z.eq("N"), n_rate, a_rate)

    # --- constructible €/m² from terrain-à-bâtir comparables ---
    comps = ingest.tab_comparables(cfg, tab, deflator=deflator)
    commune_med = float(comps["eur_m2_land"].median()) if len(comps) else None
    enough_cells = {}
    comps = comps.dropna(subset=["lon", "lat"]) if len(comps) else comps
    if len(comps):
        cpts = gpd.GeoSeries(
            gpd.points_from_xy(comps["lon"], comps["lat"]), crs=CRS_WGS84
        ).to_crs(CRS_METRIC)
        comps = comps.assign(cell=_grid_cell(cpts.x.values, cpts.y.values))
        cm = comps.groupby("cell")["eur_m2_land"].agg(["median", "count"])
        enough_cells = cm[cm["count"] >= LAND_MODEL["min_tab_sales_cell"]]["median"].to_dict()
    # commune base price: median if enough sales, else EPTB national fallback
    if commune_med is not None and len(comps) >= LAND_MODEL["min_tab_sales_commune"]:
        base = commune_med
    else:
        base = EPTB_EUR_M2_FALLBACK
    parcels["constructible_eur_m2"] = parcels["cell"].map(
        lambda c: enough_cells.get(c, base))
    # AU fermée/stricte discount (Gemini review: deferred development potential)
    parcels.loc[deferred.values, "constructible_eur_m2"] *= LAND_MODEL["au_strict_factor"]

    # --- use of building-less urban land: plan's stated use × BD TOPO cover ---
    plan = land_use.zone_use(z, parcels.get("zone_destdomi"), parcels.get("zone_libelong"))
    if land_use_shares is not None and len(land_use_shares):
        sh = parcels[["idpar"]].merge(land_use_shares, on="idpar", how="left")
        open_sh = sh["bdtopo_open_share"].fillna(0.0).set_axis(parcels.index)
        act_sh = sh["bdtopo_activity_share"].fillna(0.0).set_axis(parcels.index)
    else:
        open_sh = act_sh = pd.Series(0.0, index=parcels.index)
    parcels["bdtopo_open_share"] = open_sh
    parcels["bdtopo_activity_share"] = act_sh
    vac = parcels["land_type"].isin(["constructible", "constructible_deferred"])
    uses = land_use.vacant_use(plan, open_sh, act_sh, LAND_MODEL["land_use_cover_threshold"])
    parcels["vacant_use"] = uses["vacant_use"].where(vac, None)
    parcels["vacant_use_source"] = uses["vacant_use_source"].where(vac, None)
    open_space = vac & parcels["vacant_use"].eq(land_use.OPEN_SPACE)
    activity = vac & parcels["vacant_use"].eq(land_use.ACTIVITY)
    # open space stays inside the reform (it carries its share of today's tax
    # on unbuilt land), valued as natural land
    parcels.loc[open_space, "land_type"] = "open_space"
    parcels.loc[open_space, "ag_eur_m2"] = n_rate
    factor = pd.Series(1.0, index=parcels.index)
    factor = factor.mask(deferred.values & vac, LAND_MODEL["au_strict_factor"])
    factor = factor.mask(activity, factor * cfg.activity_land_ratio)
    parcels["vacant_price_factor"] = factor.where(vac & ~open_space, np.nan)
    parcels.loc[activity, "constructible_eur_m2"] *= cfg.activity_land_ratio
    # the same reading for built parcels: only large non-residential sites use
    # it (estimate._large_sites)
    parcels["site_use_factor"] = np.where(uses["vacant_use"].eq(land_use.ACTIVITY),
                                          cfg.activity_land_ratio, 1.0)
    if vac.any():
        a = pd.to_numeric(parcels["parcel_area_m2"], errors="coerce").fillna(0.0)
        tab_x = land_use.cross_check(plan[vac], open_sh[vac], act_sh[vac], a[vac] / 1e4,
                                     LAND_MODEL["land_use_cover_threshold"])
        print(f"  [{cfg.name}] building-less urban land: "
              f"{int(open_space.sum())} open space at the natural-land price ({a[open_space].sum() / 1e4:.1f} ha), "
              f"{int(activity.sum())} business land ({a[activity].sum() / 1e4:.1f} ha), "
              f"{int((vac & ~open_space & ~activity).sum())} housing land; "
              f"plan × BD TOPO (ha):\n{tab_x.round(1).to_string()}")

    return parcels


def date_housing(buildings, tax_year):
    """Housing takes the tax-file construction year of its parcel where there is
    one and keeps its year otherwise; other building types are left alone."""
    housing = estimate.building_type(buildings).eq("residential")
    year = buildings["idpar"].map(tax_year.set_index("idpar")["year_built_tax"])
    dated = housing & year.notna()
    out = buildings.copy()
    out["year_built"] = year.where(dated, buildings["year_built"])
    fl = buildings["footprint_m2"]
    return out, float(fl[dated].sum() / fl[housing].sum()) if housing.any() else 0.0


def housing_years(cfg, parcels, buildings, use_dpe=True, use_tax_year=True):
    """Date the housing -> (buildings, source): "tax_files" once the tax files'
    years are applied, else "certificates". The run publishes that source."""
    # Construction year of housing: the tax files' year (BDNB), below. Where it is
    # missing: the DPE construction era of the parcel, then BD TOPO's
    # date_d_apparition (unreliable, often null), then the commune's DPE median.
    # DPE diagnoses dwellings, so its years date housing only; other building
    # types keep their BD TOPO year or are taken at mid-life (improvement_value).
    if use_dpe:
        dpe_year, dpe_median = ingest.fetch_dpe_parcel_year(cfg, parcels)
        housing = estimate.building_type(buildings).eq("residential")
        if len(dpe_year):
            buildings = buildings.merge(dpe_year, on="idpar", how="left")
            buildings["year_built"] = buildings["year_built_dpe"].where(
                housing, np.nan).fillna(buildings["year_built"])
            buildings = buildings.drop(columns=["year_built_dpe"])
        # data-driven fallback for parcels with no DPE and no BD TOPO year,
        # so depreciation never degenerates to the all-NaN -> zero-building case
        if dpe_median is not None:
            buildings["year_built"] = buildings["year_built"].mask(
                housing & buildings["year_built"].isna(), dpe_median)
    if use_tax_year:
        buildings, dated = date_housing(
            buildings, ingest.fetch_tax_file_year(cfg, parcels))
        print(f"  [{cfg.name}] housing footprint dated by the tax files: {dated:.1%}")
        return buildings, "tax_files"
    return buildings, "certificates"


def prepare(cfg, layers, use_dpe=True, use_exemptions=True, deflator=None,
            use_social=True, use_bdtopo_land_use=True, use_tax_year=True):
    """Fetch + shape all inputs for one commune. `deflator` (see
    estimate.deflator_factors) brings terrain-à-bâtir prices to reference-year €.
    use_social: model social housing's exemptions today and its landlord
    category (social_housing.py); the commune-level counts are returned in
    parcels.attrs["social_housing"], the source of housing's years in
    parcels.attrs["building_years"].
    use_bdtopo_land_use: cross-check the use of building-less urban land
    against BD TOPO's land cover (land_use.py); False reads the plan alone."""
    parcels = ingest.fetch_parcels(cfg)
    sales, tab = ingest.fetch_dvf(cfg)
    buildings = ingest.fetch_buildings(cfg, parcels)
    tfpb = ingest.fetch_rei_tfpb_produit(cfg, layers=layers)

    # Zoning first: the rural-building exemption needs it, and so does the
    # classification of building-less land below.
    parcels = parcels.merge(ingest.fetch_parcel_zoning(cfg, parcels),
                            on="idpar", how="left")
    # Rural buildings (CGI 1382 6°) are outside TFPB: drop them, so a parcel
    # holding only greenhouses or barns is farmland like any other.
    if use_exemptions and len(buildings):
        rural = exemptions.rural_buildings(buildings, parcels[["idpar", "zone_typ"]])
        if rural.any():
            fl = buildings["footprint_m2"]
            print(f"  [{cfg.name}] rural buildings exempt (CGI 1382 6°): "
                  f"{int(rural.sum())} pieces, {fl[rural].sum():,.0f} m² footprint "
                  f"({100 * fl[rural].sum() / fl.sum():.1f}% of all)")
        buildings = buildings[~rural].reset_index(drop=True)

    buildings, years_source = housing_years(cfg, parcels, buildings, use_dpe, use_tax_year)

    # Parcels: official area (fallback to geometry), centroid -> grid cell
    pg = ingest.parcels_to_gdf(parcels)
    cent = pg.geometry.centroid
    parcels = parcels.copy()
    parcels["parcel_area_m2"] = pd.to_numeric(
        parcels["parcel_area_m2"], errors="coerce").astype(float)
    geo_area = pd.Series(pg.geometry.area.values, index=parcels.index)
    bad = parcels["parcel_area_m2"].isna() | (parcels["parcel_area_m2"] <= 0)
    parcels.loc[bad, "parcel_area_m2"] = geo_area[bad]
    parcels["cell"] = _grid_cell(cent.x.values, cent.y.values)

    # Category + type_local from buildings; building-less parcels are vacant
    cat = derive_parcel_category(buildings)
    parcels = parcels.merge(cat, left_on="idpar", right_index=True, how="left")
    parcels["category_fr"] = parcels["category_fr"].fillna("terrain_nu")
    parcels["type_local"] = np.where(
        parcels["category_fr"] == "maison", "Maison", "Appartement")

    # Classify-then-price land (GPU zoning + TAB comparables + SAFER)
    shares = ingest.fetch_land_use_shares(cfg, parcels) if use_bdtopo_land_use else None
    if not use_bdtopo_land_use:
        print(f"  [{cfg.name}] BD TOPO land-use cross-check OFF: plan zoning alone "
              f"decides the use of building-less land (not for publication)")
    parcels = classify_and_price_land(cfg, parcels, buildings, tab, deflator=deflator,
                                      land_use_shares=shares)

    # Obviously TFPB-exempt public property (DGFiP personnes morales, spec 0003)
    if use_exemptions:
        ex = exemptions.exempt_public(cfg, parcels, parcels["land_type"].eq("built"))
        parcels = parcels.merge(ex, on="idpar", how="left")
        parcels["is_exempt_public"] = parcels["is_exempt_public"].fillna(False).astype(bool)
        n_ex = int(parcels["is_exempt_public"].sum())
        built_ex = int((parcels["is_exempt_public"] & parcels["land_type"].eq("built")).sum())
        print(f"  [{cfg.name}] exempt public property: {n_ex} parcels "
              f"({built_ex} built), tiers {parcels['exempt_tier'].value_counts().to_dict()}")

    # Social housing: exempt or QPV-abated today (CGI 1384 A/C, 1388 bis),
    # taxed like any owner under the reform, borne by the landlord
    social_summary = None
    if use_social:
        soc, social_summary = social_housing.social_for_commune(cfg, parcels, buildings)
        parcels = parcels.merge(soc, on="idpar", how="left")
        parcels["social_share"] = parcels["social_share"].fillna(0.0)
        parcels["hlm_tax_factor"] = parcels["hlm_tax_factor"].fillna(1.0)
        parcels["rpls_dwellings"] = parcels["rpls_dwellings"].fillna(0).astype(int)
        s = social_summary
        print(f"  [{cfg.name}] social housing: {s['rpls_dwellings']} RPLS dwellings "
              f"({s['placed_dwellings']} placed), {s['exempt_dwellings']} exempt, "
              f"{s['qpv_abated_dwellings']} QPV-abated; {s['estates']} estates, "
              f"{s['social_parcels']} parcels mainly social")

    # IRIS code per parcel + Filosofi income (drives the distributional charts)
    parcels = parcels.merge(ingest.fetch_parcel_iris(cfg, parcels),
                            on="idpar", how="left")
    iris_income = ingest.fetch_filosofi_iris(cfg)

    # DVF: lat/lon -> same grid cell
    sales = sales.dropna(subset=["lat", "lon"]).copy()
    pts = gpd.GeoSeries(
        gpd.points_from_xy(sales["lon"], sales["lat"]), crs=CRS_WGS84
    ).to_crs(CRS_METRIC)
    sales["cell"] = _grid_cell(pts.x.values, pts.y.values)

    print(f"  [{cfg.name}] {len(parcels)} parcels, {len(sales)} usable DVF "
          f"sales, {parcels['cell'].nunique()} grid cells")
    print("  land_type:", parcels["land_type"].value_counts().to_dict())
    parcels.attrs["social_housing"] = social_summary
    parcels.attrs["building_years"] = years_source
    return parcels, buildings, sales, tfpb, iris_income


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("commune", choices=sorted(COMMUNES),
                    help="commune key (see config.COMMUNES)")
    ap.add_argument("--layers", nargs="+", default=["Commune", "GFP"],
                    help="REI beneficiary layers held revenue-neutral "
                         "(default: Commune GFP)")
    ap.add_argument("--out-dir", default="output")
    ap.add_argument("--no-report", action="store_true",
                    help="CSV only, skip the PNG charts")
    ap.add_argument("--no-dpe", action="store_true",
                    help="don't anchor construction year on DPE (BD TOPO only) "
                         "— for the depreciation side-by-side")
    ap.add_argument("--no-tax-year", action="store_true",
                    help="don't date housing from the tax files (BDNB); DPE and the "
                         "commune median only (before/after comparison)")
    ap.add_argument("--no-exemptions", action="store_true",
                    help="don't flag exempt public property (before/after comparison)")
    ap.add_argument("--no-social-housing", action="store_true",
                    help="don't model social housing's exemptions today nor its "
                         "landlord category (before/after comparison)")
    ap.add_argument("--no-bdtopo-land-use", action="store_true",
                    help="don't cross-check building-less urban land against BD TOPO's "
                         "land cover; the plan's zoning alone decides its use "
                         "(offline validation only, not for publication)")
    ap.add_argument("--no-unbuilt-tax", action="store_true",
                    help="don't replace the tax on non-agricultural unbuilt land "
                         "(TFPNB, TAFNB): building-less parcels then pay nothing "
                         "today in the model (before/after comparison)")
    ap.add_argument("--no-deflator", action="store_true",
                    help="don't deflate DVF prices to the reference year "
                         "(for the before/after comparison)")
    ap.add_argument("--baseline", choices=("calibrated", "floor"), default="calibrated",
                    help="today's tax: calibrated to the commune's REI split by tax "
                         "group (default), or shared by plain floor area (sensitivity)")
    ap.add_argument("--land", choices=("site", "current"), default=None,
                    help="land of built parcels: site value at the zone's typical "
                         "density (default, config.SITE_VALUE) or the residual at "
                         "the existing density (sensitivity)")
    ap.add_argument("--site-elasticity", type=float, default=None,
                    help="override SITE_VALUE density_elasticity (sensitivity)")
    ap.add_argument("--site-ref-quantile", type=float, default=None,
                    help="override SITE_VALUE ref_density_quantile (sensitivity)")
    ap.add_argument("--cache-dir", default=None,
                    help="cache raw downloads here (resumable batch runs); "
                         "default: env LVTFR_CACHE_DIR, else no cache")
    args = ap.parse_args()
    if args.cache_dir:
        ingest.CACHE_DIR = args.cache_dir

    cfg = COMMUNES[args.commune]
    if args.land:
        import dataclasses
        cfg = dataclasses.replace(cfg, land_concept=args.land)
    site_value = {k: v for k, v in (("density_elasticity", args.site_elasticity),
                                    ("ref_density_quantile", args.site_ref_quantile))
                  if v is not None} or None
    print(f"=== {cfg.name} ({cfg.insee_code}, dep {cfg.departement}) ===")
    deflator = None if args.no_deflator else estimate.deflator_factors(cfg)
    if deflator:
        for typ, f in deflator.items():
            print(f"  [{cfg.name}] price deflator {typ}: "
                  + ", ".join(f"{y} ×{v:.3f}" for y, v in sorted(f.items())))
    parcels, buildings, sales, tfpb, iris_income = prepare(
        cfg, tuple(args.layers), use_dpe=not args.no_dpe,
        use_exemptions=not args.no_exemptions, deflator=deflator,
        use_social=not args.no_social_housing,
        use_bdtopo_land_use=not args.no_bdtopo_land_use,
        use_tax_year=not args.no_tax_year)
    social_summary = parcels.attrs.get("social_housing")

    split = None
    if args.baseline == "calibrated":
        try:
            split = ingest.fetch_rei_baseline_split(cfg)
        except ingest.IngestUnavailable as exc:
            print(f"  [{cfg.name}] baseline split unavailable ({exc}); "
                  f"today's tax shared by floor area")

    # The reform replaces the TFPNB and TAFNB on non-agricultural unbuilt land
    unbuilt = None
    if not args.no_unbuilt_tax:
        try:
            unbuilt = ingest.fetch_rei_unbuilt_replaced(cfg, layers=tuple(args.layers))
        except ingest.IngestUnavailable as exc:
            print(f"  [{cfg.name}] unbuilt-land tax unavailable ({exc}); "
                  f"nothing replaced, building-less parcels pay 0 today")
        # 0.02–2.9 % of the built tax across the 188 communes: far above that,
        # the REI answer is wrong, not the commune
        if unbuilt and not unbuilt["amount"] <= rp.MAX_UNBUILT_SHARE_OF_TFPB * tfpb:
            print(f"  [{cfg.name}] unbuilt-land tax €{unbuilt['amount']:,.0f} implausible "
                  f"against €{tfpb:,.0f} of TFPB; nothing replaced")
            unbuilt = None

    out = rp.run(parcels, buildings, sales, tfpb, iris_income=iris_income,
                 out_dir=args.out_dir, make_report=not args.no_report, cfg=cfg,
                 deflator=deflator, baseline_split=split, site_value=site_value,
                 social_summary=social_summary, unbuilt_replaced=unbuilt,
                 building_years=parcels.attrs["building_years"])

    print("\n--- sanity checks -------------------------------------")
    print(f"rows exported: {len(out)}")
    rev_ok = abs(out["new_tax"].sum() / out["current_tax"].sum() - 1) < 0.01
    print(f"revenue neutrality within 1%: {rev_ok}")
    chg = out.groupby("property_category")["tax_change_pct"].median().round(1)
    print("median tax change % by category:\n", chg.to_string())

    # land-class composition of the levy (validates the classify-then-price fix:
    # agricultural/natural land should bear a tiny share)
    o = out.reset_index(drop=True)
    o["land_type"] = parcels.reset_index(drop=True)["land_type"].values
    lc = o.groupby("land_type").agg(
        parcels=("new_tax", "size"),
        levy_eur=("new_tax", "sum"),
    )
    lc["levy_pct"] = (100 * lc["levy_eur"] / o["new_tax"].sum()).round(1)
    lc["levy_eur"] = lc["levy_eur"].round(0)
    print("levy borne by land class:\n", lc.sort_values("levy_eur").to_string())

    # Local audit file (output/ is git-ignored; NEVER published — per-parcel
    # imputations are only honest in aggregate). Lets the validation pass check
    # e.g. which zoning labels the building-less 'constructible' land carries.
    from pathlib import Path
    from config import slug_of
    p = parcels.reset_index(drop=True)
    diag = pd.DataFrame({
        "idpar": p["idpar"].values,
        "land_type": p["land_type"].values,
        "zone_typ": p.get("zone_typ", pd.Series([None] * len(p))).values,
        "zone_libelle": p.get("zone_libelle", pd.Series([None] * len(p))).values,
        "category_fr": p["category_fr"].values,
        "parcel_area_m2": p["parcel_area_m2"].values,
        "land_value": o["taxable_land_value"].values,
        "improvement_value": o["taxable_improvement_value"].values,
        "current_tax": o["current_tax"].values,
        "new_tax": o["new_tax"].values,
        "is_exempt_public": p.get("is_exempt_public",
                                  pd.Series([False] * len(p))).values,
        "exempt_tier": p.get("exempt_tier", pd.Series([None] * len(p))).values,
    })
    ddir = Path(args.out_dir) / "diagnostics"
    ddir.mkdir(parents=True, exist_ok=True)
    diag.to_csv(ddir / f"{slug_of(cfg)}_parcels.csv", index=False)


if __name__ == "__main__":
    main()
