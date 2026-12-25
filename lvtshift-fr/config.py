"""
Configuration for LVTShift-FR: French commune LVT simulation on open data.

All URLs documented as of June 2026 — verify before first run, these
endpoints occasionally move. Network access required for ingest only.
"""

import math
import numbers
from dataclasses import dataclass, field
from types import MappingProxyType


# Habitable area ÷ the model's floor area (BD TOPO footprint × storeys), by DVF
# type, measured on 35 communes from DPE habitable surfaces matched to BD TOPO
# buildings by RNB id (area-weighted; flats 0.59-0.68, houses 0.58-0.66). BD
# TOPO counts attics, raised basements and technical levels as storeys, so
# this is well below a true habitable ÷ gross ratio.
NET_TO_GROSS_DEFAULT = {"Appartement": 0.64, "Maison": 0.61}
# Habitable ÷ true gross area behind the construction costs; dividing a cost by
# it gives the cost per habitable m². Flats: the cost research converted social
# housing costs per m² of surface utile with SU ÷ gross = 0.74, and SU (which
# adds half the annexes) is 1.03-1.05 × habitable area, so 0.74 ÷ 1.04 ≈ 0.71.
# Houses: habitable ÷ gross external ≈ 0.82 (desk estimate: SDP ÷ gross
# 0.85-0.90 × habitable ÷ SDP ≈ 0.93-0.95).
COST_NET_TO_GROSS_DEFAULT = {"Appartement": 0.71, "Maison": 0.82}
# Activity (business-zone) land as a share of the local terrain-à-bâtir price:
# open DVF 2023-24 activity-land sales vs residential land, 93: 381/658 = 0.58,
# 94: 282/771 = 0.37, Métropole de Lyon 0.29-0.40 (n ≈ 20-80, judgement).
# A share of the local price keeps the location gradient that a flat
# departmental price would lose (Rungis vs Santeny).
ACTIVITY_LAND_RATIO_DEFAULT = 0.45
ACTIVITY_LAND_RATIO_LYON = 0.35
ACTIVITY_LAND_RATIO_MIN = 0.05        # below this is a typo, not a market
# A shed on a farm-sized parcel outside urban zoning: only a yard of this many
# times its floor area is building land (logistics plots run ~2-2.5x the
# footprint; judgement), the rest is farmland.
DRC_CURTILAGE_FACTOR = 3.0

COST_MAX_EUR_M2 = 20_000.0            # catches unit typos (e.g. € per ft², k€)
AREA_RATIO_TYPES = frozenset({"Appartement", "Maison"})
AREA_RATIO_BOUNDS = (0.3, 1.0)        # plausible habitable ÷ gross range


def check_area_ratios(ratios, name: str = "net_to_gross") -> MappingProxyType:
    """Validate a {type_local: habitable ÷ gross} map and return a read-only copy.

    Exactly the DVF types 'Appartement' and 'Maison' (a misspelt key would
    silently fall back to the flat ratio), each a real number (not a bool or
    a string) within AREA_RATIO_BOUNDS.
    """
    if not hasattr(ratios, "items"):
        raise TypeError(f"{name} must be a mapping, got {type(ratios).__name__}")
    keys = set(ratios)
    if keys != AREA_RATIO_TYPES:
        raise ValueError(f"{name} must have exactly the keys {sorted(AREA_RATIO_TYPES)}, "
                         f"got {sorted(map(str, keys))}")
    lo, hi = AREA_RATIO_BOUNDS
    out = {}
    for k, v in ratios.items():
        if isinstance(v, (bool, str)) or not isinstance(v, numbers.Real):
            raise TypeError(f"{name}[{k!r}] must be a number, got {v!r}")
        v = float(v)
        if not (math.isfinite(v) and lo <= v <= hi):
            raise ValueError(f"{name}[{k!r}] must be in [{lo}, {hi}], got {v!r}")
        out[k] = v
    return MappingProxyType(out)


@dataclass
class CommuneConfig:
    insee_code: str          # e.g. "38185" Grenoble, "74012" Annemasse
    name: str
    departement: str         # "38", "74"
    # DVF years to pool for the hedonic model (more years = more obs,
    # but deflate to a common year with the INSEE/Notaires index)
    dvf_years: tuple = (2021, 2022, 2023, 2024, 2025)
    reference_year: int = 2025
    # Construction cost: 2025 € per m² of GROSS floor area (BD TOPO footprint ×
    # storeys), building only (hors foncier, hors VRD), fees and 20 % VAT
    # included. See the calibration note above the commune list.
    construction_cost_eur_m2: float = 1900.0
    # Business (activity) land as a share of the local terrain-à-bâtir price,
    # for sheds valued by depreciated replacement cost (BUILDING_TYPES).
    activity_land_ratio: float = ACTIVITY_LAND_RATIO_DEFAULT
    # Optional cost for houses (type_local 'Maison'), on the same basis as
    # construction_cost_eur_m2 (per true-gross m², turnkey, fees and VAT in).
    # construction_cost_eur_m2 is calibrated on collective housing; houses are
    # priced on the EPTB new-house survey instead (cheaper per m² around Paris,
    # dearer around Lyon). None keeps the one commune cost for every type (the
    # pilot communes, whose costs are already house-based).
    house_cost_eur_m2: float | None = None
    # Both sides of the residual are put on habitable area (METHODOLOGY §3.1):
    # habitable = net_to_gross[type] × the model's floor area; market value =
    # DVF €/m² (habitable) × habitable area; building value = cost per
    # habitable m² (construction_cost_eur_m2 ÷ cost_net_to_gross[type]) ×
    # habitable area. The land share then depends on cost_net_to_gross, not on
    # the measured net_to_gross, which only sets the euro level.
    net_to_gross: dict = field(default_factory=lambda: dict(NET_TO_GROSS_DEFAULT))
    cost_net_to_gross: dict = field(
        default_factory=lambda: dict(COST_NET_TO_GROSS_DEFAULT))
    # Depreciation: straight-line floor model. A building loses
    # (1 - floor) of replacement value linearly over `dep_years`, never
    # below `dep_floor` (structures retain site-prep / shell value).
    dep_years: int = 80
    dep_floor: float = 0.25
    # Maintained stock: where neighbourhood prices far exceed rebuild cost,
    # owners renovate, so age stops measuring wear (effective age, see
    # METHODOLOGY §3.1). Effective age = w·min(age, cap) + (1−w)·age, with w
    # ramping linearly from 0 to 1 as q = IRIS median price/m² ÷ construction
    # cost goes from dep_q_ramp[0] to dep_q_ramp[1]. None disables it.
    dep_maintained_age_cap: int | None = 30
    dep_q_ramp: tuple = (1.2, 2.5)
    # Land share sanity anchors (INSEE comptes de patrimoine: terrains bâtis
    # ~45-50% of household real estate nationally; dense cores higher,
    # periphery lower). Used to clip/flag, not to impose.
    land_share_bounds: tuple = (0.15, 0.85)
    # Land of built parcels: "site" (as if vacant at the zone's typical
    # density, SITE_VALUE) or "current" (the residual at the existing density).
    land_concept: str = "site"
    # The reform's tax base. None (the published model since 2026-11-11):
    # land only, buildings untaxed (the TVTN). A number: a split-rate tax with
    # land taxed that many times the building rate (LVTShift's convention;
    # 4.0 was published until then).
    split_rate_ratio: float | None = None
    # Paris / Lyon / Marseille: the commune levies the taxe foncière under its
    # own INSEE code (75056, 69123 — the code REI is keyed on), but cadastre,
    # DVF, DPE and IRIS are published per *arrondissement* (75101…75120,
    # 69381…69389). `sub_codes` lists those data codes; empty = ordinary
    # commune whose data and levy share one code.
    sub_codes: tuple = ()
    # Output-file/registry key override (ASCII); default derives from name.
    key: str = ""

    def __post_init__(self):
        # INSEE codes go into OFGL/WFS query strings: digits only (2A/2B Corsica)
        import re
        for c in (self.insee_code, *self.sub_codes):
            if not (isinstance(c, str) and re.fullmatch(r"\d{5}|2[AB]\d{3}", c)):
                raise ValueError(f"invalid INSEE code {c!r}")
        if not (isinstance(self.departement, str)
                and re.fullmatch(r"\d{2,3}|2[AB]", self.departement)):
            raise ValueError(f"invalid département {self.departement!r}")
        # validate once at construction, and freeze the maps so a later edit to
        # one config can never leak into another that shares them (copy.copy)
        self.net_to_gross = check_area_ratios(self.net_to_gross, "net_to_gross")
        self.cost_net_to_gross = check_area_ratios(self.cost_net_to_gross,
                                                   "cost_net_to_gross")
        r = self.activity_land_ratio
        if isinstance(r, (bool, str)) or not isinstance(r, numbers.Real) \
                or not (math.isfinite(r) and ACTIVITY_LAND_RATIO_MIN <= r <= 1):
            raise ValueError(f"activity_land_ratio must be in "
                             f"[{ACTIVITY_LAND_RATIO_MIN}, 1], got {r!r}")
        self.activity_land_ratio = float(r)
        if self.land_concept not in ("site", "current"):
            raise ValueError(f"land_concept must be 'site' or 'current', "
                             f"got {self.land_concept!r}")
        for name in ("construction_cost_eur_m2", "house_cost_eur_m2"):
            v = getattr(self, name)
            if v is None and name == "house_cost_eur_m2":
                continue
            if isinstance(v, (bool, str)) or not isinstance(v, numbers.Real) \
                    or not (math.isfinite(v) and 0 < v <= COST_MAX_EUR_M2):
                raise ValueError(f"{name} must be a number in (0, {COST_MAX_EUR_M2:g}], "
                                 f"got {v!r}")
            setattr(self, name, float(v))     # plain float: JSON-safe export

    @property
    def house_cost(self) -> float:
        """Cost per true-gross m² applied to houses (falls back to the commune cost)."""
        return float(self.construction_cost_eur_m2 if self.house_cost_eur_m2 is None
                     else self.house_cost_eur_m2)

    @property
    def data_codes(self) -> tuple:
        """INSEE codes under which parcel-level open data are published."""
        return tuple(self.sub_codes) or (self.insee_code,)

    @property
    def slug(self) -> str:
        """Output-file stem (output/<slug>.csv). Legacy panel communes keep
        their historical name-derived stem; new configs use the ASCII key."""
        return self.key or self.name.lower().replace(" ", "")


# ------------------------------------------------------------------ #
# Open data endpoints (verify at runtime; all Licence Ouverte / Etalab)
# ------------------------------------------------------------------ #

DATA_SOURCES = {
    # DVF géolocalisé (Etalab): per-commune CSV, 5 rolling years
    # pattern: {year}, {dep}, {insee}
    "dvf": "https://files.data.gouv.fr/geo-dvf/latest/csv/{year}/communes/{dep}/{insee}.csv",

    # Cadastre Etalab: parcel polygons (geojson.gz), per commune
    "cadastre_parcelles": (
        "https://cadastre.data.gouv.fr/data/etalab-cadastre/latest/"
        "geojson/communes/{dep}/{insee}/cadastre-{insee}-parcelles.json.gz"
    ),

    # Buildings: BD TOPO V3 'batiment' via IGN Géoplateforme WFS (chosen over
    # the multi-GB BDNB departmental packages). The layer carries everything we
    # need per-commune, no bulk download: footprint geometry, hauteur,
    # nombre_d_etages, nombre_de_logements, usage_1, date_d_apparition, plus
    # appariement_fichiers_fonciers (the FF-match quality flag — same content
    # BDNB exposes, since both inherit the CEREMA MAJIC match). Queried by
    # commune bbox in EPSG:2154, paginated (5000/req). See ingest.fetch_buildings.
    "bdtopo_wfs": "https://data.geopf.fr/wfs/ows",

    # BDNB kept only as documentation/fallback if a richer building match is
    # ever needed (departmental download from data.gouv.fr 'bdnb').
    "bdnb_info": "https://www.data.gouv.fr/fr/datasets/base-de-donnees-nationale-des-batiments/",

    # Géoportail de l'Urbanisme (GPU) zoning, same Géoplateforme WFS as BD TOPO.
    # Layer 'wfs_du:zone_urba' carries typezone U/AU/A/N — the legal
    # constructibility signal used to classify building-less parcels (priced as
    # development land vs agricultural/natural land). Queried by commune bbox.
    "gpu_zone_urba_layer": "wfs_du:zone_urba",

    # BDNB (CSTB, Licence Ouverte 2.0): construction year of each building group
    # from the tax files (fichiers fonciers), linked to cadastral parcels. One
    # archive per department; ingest reads two of its tables by HTTP ranges, not
    # the whole file (0.2-1.4 GB). The release is pinned so runs are repeatable.
    "bdnb_departement_zip": (
        "https://open-data.s3.fr-par.scw.cloud/bdnb_millesime_2026-02-b/"
        "millesime_2026-02-b_dep{dep}/open_data_millesime_2026-02-b_dep{dep}_csv.zip"
    ),

    # DPE logements existants (ADEME, depuis juillet 2021): data-fair API,
    # filter by code_insee_ban. We use `periode_construction` (era band) +
    # `_geopoint` to anchor depreciation per parcel — far better than BD TOPO's
    # date_d_apparition, which is the database first-appearance date (often
    # null: 100 % of Cahors buildings) not a true construction year.
    # Caveat: residential only, and covers diagnosed dwellings (sale/rental/
    # renovation), so it under-covers never-traded and non-residential stock.
    # Second choice, for housing the BDNB does not date.
    "dpe_lines": (
        "https://data.ademe.fr/data-fair/api/v1/datasets/"
        "meg-83tjwtg8dyz4vv7h1dqe/lines"
    ),

    # REI (DGFiP), territorialised at commune level by OFGL on an Opendatasoft
    # API. Long format: one row per commune × dispositif_fiscal × variable,
    # keyed on `idcom` (INSEE code). Foncier bâti is dispositif_fiscal="FB";
    # the revenue target is the "MONTANT RÉEL" line per beneficiary layer
    # (destinataire Commune / GFP). See ingest.fetch_rei_tfpb_produit.
    "ofgl_rei": "https://data.ofgl.fr/api/explore/v2.1/catalog/datasets/rei/records",
    "ofgl_base_fiscale": ("https://data.ofgl.fr/api/explore/v2.1/catalog/datasets/"
                          "base-fiscale-simplifiee/records"),

    # DGFiP « Fichiers des locaux et des parcelles des personnes morales »
    # (Licence Ouverte 2.0, annual). Catalog of yearly zip attachments; ids change
    # every vintage, so exemptions._attachments() matches them by pattern.
    # DGFiP REI 2017 (Licence Ouverte 2.0): the last year whose taxe d'habitation
    # still covered every occupied dwelling. 0.5 x J11 / E11 estimates the
    # housing share of a commune's TFPB base (ingest.fetch_th2017_housing_share;
    # docs/research/tfpb-baseline-calibration.md §9.5). Zip of ≈ 94 MB, read once.
    "rei_2017_zip": ("https://data.economie.gouv.fr/api/v2/catalog/datasets/"
                     "impots-locaux-fichier-de-recensement-des-elements-dimposition-a-la-fiscalite-dir/"
                     "attachments/rei_2017_fichier_notice_trace_zip"),
    "pm_catalog": ("https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/"
                   "fichiers-des-locaux-et-des-parcelles-des-personnes-morales/attachments"),
    # SDES RPLS, « Données détaillées au logement » (DiDo; Licence Ouverte; one
    # row per social dwelling, Lambert-93 coordinates). DEPCOM takes the data
    # codes (arrondissements for Paris / Lyon). `rows` gives the count, checked
    # against the CSV; the CSV answers 400 « Le fichier est vide » for 0 rows.
    # Diffusion rules: social_housing.py docstring.
    "rpls_rows": ("https://data.statistiques.developpement-durable.gouv.fr/dido/api/v1/"
                  "datafiles/f3c2f2cb-8fb1-40fd-8733-964247744c9a/rows?millesime={millesime}"
                  "&pageSize=10&columns=DEPCOM&DEPCOM=eq:{code}"),
    "rpls_csv": ("https://data.statistiques.developpement-durable.gouv.fr/dido/api/v1/"
                 "datafiles/f3c2f2cb-8fb1-40fd-8733-964247744c9a/csv?millesime={millesime}"
                 "&withColumnName=true&withColumnDescription=false&withColumnUnit=false"
                 "&DEPCOM=eq:{code}&columns={columns}"),
    # Notaires-INSEE « indice des prix des logements anciens » (IPLA), quarterly,
    # base 100 = 2015, série brute, via the INSEE BDM SDMX API (no key). One
    # series per idbank; see PRICE_INDEX_IDBANKS for the geography mapping.
    "insee_bdm_series": "https://bdm.insee.fr/series/sdmx/data/SERIES_BDM/{idbank}?startPeriod={start}",

    # Filosofi (INSEE): IRIS-level income, 2021 vintage. NB: INSEE published a
    # « Filosofi 2 » 2023 vintage with IRIS-level indicators in May 2026
    # (methodological break, not directly comparable with 2021); 2021 is
    # retained here pending evaluation — see METHODOLOGY §6. CSV zip ->
    # BASE_TD_FILO_IRIS_2021_DISP.csv (sep ';'), keyed on IRIS (9-digit
    # code_iris), median = DISP_MED21. Covers communes >= 5 000 inhabitants only.
    "filosofi_iris_csv": "https://www.insee.fr/fr/statistiques/fichier/8229323/BASE_TD_FILO_IRIS_2021_DISP_CSV.zip",

    # IRIS contours, same Géoplateforme WFS. Layer attribute code_iris is the
    # 9-digit IRIS code that joins to Filosofi. Queried by commune bbox.
    "iris_contours_layer": "STATISTICALUNITS.IRIS:contours_iris",
}

# ------------------------------------------------------------------ #
# Communes
# ------------------------------------------------------------------ #
# construction_cost_eur_m2 is the turnkey replacement cost of a modern
# equivalent building: 2025 €, per m² of gross floor area, hors foncier and hors
# VRD, architects'/engineers' fees and 20 % VAT included, developer margin
# excluded. Paris, the Paris inner ring (incl. Montreuil), Lyon (incl.
# Villeurbanne) and the Lyon ring are calibrated on the DHUP/SISAL « Bilan des
# logements aidés » 2021-22 building-only cost of new social housing, indexed
# to 2025 with INSEE BT01 and converted to gross area (METHODOLOGY §3.1):
# central values, plausible ranges Paris 2 350-3 100, inner ring 2 150-2 700,
# Lyon 1 750-2 300, Lyon ring 1 600-2 100. Houses in those areas take their own
# house_cost_eur_m2, on the EPTB new-house survey (docs/research/house-costs-2025.md):
# Paris 2 300, inner ring 2 100, Lyon 2 400, Lyon ring 2 250 per true-gross m².
# The ten territories added in December 2026 follow the same method for flats
# and houses (docs/research/new-territory-costs-2026-12.md).
# The other panel communes keep their
# pilot values on the SDES house-cost survey (EPTB) gradient. A ±15 % move
# flows linearly into improvement value: a first-order sensitivity, reported
# alongside the land-share band.

# Pre-existing (Alpes / Haute-Savoie)
GRENOBLE = CommuneConfig("38185", "Grenoble", "38", construction_cost_eur_m2=1900.0)
ANNEMASSE = CommuneConfig("74012", "Annemasse", "74", construction_cost_eur_m2=1900.0)

# Representative pilot set (geographically + typologically diverse).
# NB: inner Lyon uses Villeurbanne, not a Lyon arrondissement — Paris/Lyon/
# Marseille arrondissements have INSEE codes for cadastre/DVF/buildings but no
# separate taxe foncière (the city + métropole levy it), so OFGL's REI carries
# no per-arrondissement FB produit. Villeurbanne is the dense, fiscally
# autonomous inner-ring commune of the Lyon core.
VILLEURBANNE = CommuneConfig(       # dense inner-Lyon-core commune (Rhône)
    "69266", "Villeurbanne", "69", construction_cost_eur_m2=2000.0,
    house_cost_eur_m2=2400.0, activity_land_ratio=ACTIVITY_LAND_RATIO_LYON)
ROUBAIX = CommuneConfig(            # post-industrial Nord metro, high vacancy
    "59512", "Roubaix", "59", construction_cost_eur_m2=1750.0)
CAHORS = CommuneConfig(             # le Lot préfecture, small rural town
    "46042", "Cahors", "46", construction_cost_eur_m2=1650.0)
MONTREUIL = CommuneConfig(          # Île-de-France inner suburb (Seine-St-Denis)
    "93048", "Montreuil", "93", construction_cost_eur_m2=2400.0,
    house_cost_eur_m2=2100.0)
FIGEAC = CommuneConfig(             # second town of le Lot, deep-rural contrast
    "46102", "Figeac", "46", construction_cost_eur_m2=1600.0)
SETE = CommuneConfig(               # Méditerranée — port/tourist, second homes
    "34301", "Sète", "34", construction_cost_eur_m2=1850.0)
LA_ROCHELLE = CommuneConfig(        # Atlantique — prosperous tourist port
    "17300", "La Rochelle", "17", construction_cost_eur_m2=1850.0)
MULHOUSE = CommuneConfig(           # Est/Rhin — Alsatian post-industrial, vacant
    "68224", "Mulhouse", "68", construction_cost_eur_m2=1800.0)

# Intra-muros Paris and Lyon: one fiscal commune (REI code) whose parcel data
# live under the arrondissement codes. Construction costs: see the
# calibration note above.
PARIS = CommuneConfig(
    "75056", "Paris", "75", construction_cost_eur_m2=2650.0, house_cost_eur_m2=2300.0,
    sub_codes=tuple(f"751{n:02d}" for n in range(1, 21)), key="paris")
LYON = CommuneConfig(
    "69123", "Lyon", "69", construction_cost_eur_m2=2000.0, house_cost_eur_m2=2400.0,
    activity_land_ratio=ACTIVITY_LAND_RATIO_LYON,
    sub_codes=tuple(f"6938{n}" for n in range(1, 10)), key="lyon")

# Additional communes & territories from the comparison video (2026-12-01)
LILLE = CommuneConfig(
    "59350", "Lille", "59", construction_cost_eur_m2=1950.0, house_cost_eur_m2=2100.0, key="lille")
BREST = CommuneConfig(
    "29019", "Brest", "29", construction_cost_eur_m2=2100.0, house_cost_eur_m2=2400.0, key="brest")
BOURG_EN_BRESSE = CommuneConfig(
    "01053", "Bourg-en-Bresse", "01", construction_cost_eur_m2=1650.0, house_cost_eur_m2=2050.0, key="bourg-en-bresse")
ANGOULEME = CommuneConfig(
    "16015", "Angoulême", "16", construction_cost_eur_m2=1650.0, house_cost_eur_m2=1750.0, key="angouleme")
EPERNAY = CommuneConfig(
    "51230", "Épernay", "51", construction_cost_eur_m2=1650.0, house_cost_eur_m2=1900.0, key="epernay")
MARBOZ = CommuneConfig(
    "01232", "Marboz", "01", construction_cost_eur_m2=1650.0, house_cost_eur_m2=2050.0, key="marboz")
GIMONT = CommuneConfig(
    "32147", "Gimont", "32", construction_cost_eur_m2=1600.0, house_cost_eur_m2=1850.0, key="gimont")
EQUENNES_ERAMECOURT = CommuneConfig(
    "80276", "Équennes-Éramecourt", "80", construction_cost_eur_m2=1750.0, house_cost_eur_m2=1800.0, key="equennes-eramecourt")

# Registry for the CLI / run_commune driver (--commune <key>)
COMMUNES = {
    "grenoble": GRENOBLE, "annemasse": ANNEMASSE,
    "villeurbanne": VILLEURBANNE, "roubaix": ROUBAIX, "cahors": CAHORS,
    "montreuil": MONTREUIL, "figeac": FIGEAC,
    "sete": SETE, "larochelle": LA_ROCHELLE, "mulhouse": MULHOUSE,
    "paris": PARIS, "lyon": LYON,
    "lille": LILLE, "brest": BREST,
    "bourg-en-bresse": BOURG_EN_BRESSE, "angouleme": ANGOULEME, "epernay": EPERNAY,
    "marboz": MARBOZ, "gimont": GIMONT, "equennes-eramecourt": EQUENNES_ERAMECOURT,
}


# ------------------------------------------------------------------ #
# Extra-muros territories (inner rings), modelled commune by commune
# ------------------------------------------------------------------ #
# Each member commune is run on its OWN levy and held revenue-neutral on its
# own (communes set their own TFPB rate — the legally realistic case); the
# territory figures are then aggregates of those per-commune runs, never a
# pooled metropolitan rate. Membership is frozen in territories.py.
from territories import (  # noqa: E402
    BREST_METROPOLE,
    LILLE_PREMIERE_COURONNE,
    LYON_EXTRA_MUROS,
    PARIS_EXTRA_MUROS,
)

# Communes published individually on the site (the panel + Paris + Lyon).
# Territory members are published only inside their territory aggregate —
# 177 extra picker entries would swamp the explorer and its bundle.
SITE_COMMUNES = tuple(COMMUNES)

# Construction cost by territory (calibration note above; the Paris ring
# shares Montreuil's value).
TERRITORY_COST_EUR_M2 = {
    "paris-extra-muros": 2400.0,
    "lyon-extra-muros": 1850.0,
    "lille-premiere-couronne": 1850.0,
    "brest-metropole": 2000.0,
}
# House cost by territory (docs/research/house-costs-2025.md): EPTB 2024 per m²
# SDP, indexed, finishing/fees/plot uplifts, ÷ 0.90 habitable/SDP, × 0.82.
TERRITORY_HOUSE_COST_EUR_M2 = {
    "paris-extra-muros": 2100.0,
    "lyon-extra-muros": 2250.0,
    "lille-premiere-couronne": 1950.0,
    "brest-metropole": 2250.0,
}
TERRITORY_ACTIVITY_LAND_RATIO = {
    "paris-extra-muros": ACTIVITY_LAND_RATIO_DEFAULT,
    "lyon-extra-muros": ACTIVITY_LAND_RATIO_LYON,
    "lille-premiere-couronne": ACTIVITY_LAND_RATIO_DEFAULT,
    "brest-metropole": ACTIVITY_LAND_RATIO_DEFAULT,
}


def commune_key(name: str) -> str:
    """ASCII registry/site key for a commune name: 'L'Haÿ-les-Roses' -> 'l-hay-les-roses'."""
    import re
    import unicodedata
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def _territory_members(rows, territory: str) -> list:
    """Member keys for a territory, registering a config for each commune.

    Reuses an existing panel config when the INSEE code is already configured
    (Montreuil, Villeurbanne), so a commune is never modelled twice with
    different parameters.
    """
    by_insee = {c.insee_code: k for k, c in COMMUNES.items()}
    keys = []
    for insee, name, dep in rows:
        if insee in by_insee:
            keys.append(by_insee[insee])
            continue
        key = commune_key(name)
        if key in COMMUNES:
            raise ValueError(f"commune key collision: {key} ({insee})")
        COMMUNES[key] = CommuneConfig(
            insee, name, dep, key=key,
            construction_cost_eur_m2=TERRITORY_COST_EUR_M2[territory],
            house_cost_eur_m2=TERRITORY_HOUSE_COST_EUR_M2[territory],
            activity_land_ratio=TERRITORY_ACTIVITY_LAND_RATIO[territory])
        keys.append(key)
    return keys


TERRITORIES = {
    "paris-extra-muros": {
        "name": "Paris extra-muros (petite couronne)",
        "departement": "92/93/94",
        "members": _territory_members(PARIS_EXTRA_MUROS, "paris-extra-muros"),
    },
    "lyon-extra-muros": {
        "name": "Lyon extra-muros (Métropole hors Lyon)",
        "departement": "69",
        "members": _territory_members(LYON_EXTRA_MUROS, "lyon-extra-muros"),
    },
    "lille-premiere-couronne": {
        "name": "Lille et première couronne",
        "departement": "59",
        "members": _territory_members(LILLE_PREMIERE_COURONNE, "lille-premiere-couronne"),
    },
    "brest-metropole": {
        "name": "Brest et Brest métropole",
        "departement": "29",
        "members": _territory_members(BREST_METROPOLE, "brest-metropole"),
    },
}

# Keys of the Métropole de Lyon communes (price-index geography).
LYON_METROPOLE_KEYS = frozenset(TERRITORIES["lyon-extra-muros"]["members"])


# ------------------------------------------------------------------ #
# Land-valuation benchmarks (classify-then-price; see THEORY.md)
# ------------------------------------------------------------------ #
# Building-less parcels are classified by GPU zoning (U/AU -> constructible,
# A/N -> agricultural/natural) and priced against the right open benchmark.
# These tables are *pilot* anchors — refine from the primary sources before
# publication. Crucially, agricultural land is ~2-3 orders of magnitude cheaper
# than building land, so getting the *class* right matters far more than the
# exact €/m²: a ±50 % error on a 0.6 €/m² farm rate is immaterial to the levy.

# SAFER « Le prix des terres », édition 2025 (marché 2024), €/m² (= €/ha ÷
# 10 000), terres & prés libres. The 6 400 €/ha national figure is from the
# 2025 publication covering 2024 sales — NOT the 2024 publication, which
# reported 6 200 €/ha for 2023 sales (the 2026 edition, 2025 sales, gives
# 6 460). National default 0.64; a few pilot départements nudged on the SAFER
# gradient. Natural/forest (N zones) priced slightly below cropland.
AG_EUR_M2_BY_DEP = {           # (agricultural A, natural/forest N)
    "_default": (0.64, 0.49),
    "46": (0.45, 0.35),        # Lot — Sud-Ouest, cheaper upland
    "93": (1.00, 0.60),        # Seine-St-Denis — rich Plaine-de-France cropland
    "59": (0.85, 0.50),        # Nord — productive cropland
    "69": (0.70, 0.50),        # Rhône
    "74": (0.75, 0.55),        # Haute-Savoie
    "38": (0.60, 0.45),        # Isère
    "34": (0.80, 0.50),        # Hérault — Méditerranée, vignoble/maraîchage
    "17": (0.75, 0.45),        # Charente-Maritime — Atlantique cropland
    "68": (0.95, 0.55),        # Haut-Rhin — rich Alsatian plain
    # Petite couronne: almost no A/N zoning survives; the few parcels are
    # parks/allotments. Priced on the Île-de-France cropland anchor (as 93).
    "75": (1.00, 0.60),
    "92": (1.00, 0.60),
    "94": (1.00, 0.60),
}

# EPTB (SDES) building-plot €/m² fallback when a commune has too few DVF
# terrain-à-bâtir sales for a reliable local median. National métropole ~99 €/m²
# (2023); kept as a single conservative national anchor (the commune DVF median
# is always preferred when available).
EPTB_EUR_M2_FALLBACK = 99.0

# Price deflator (spec 0001). DVF sales are pooled over `dvf_years`; prices rose
# to 2022 and then corrected, by very different amounts by place (Paris flats
# −10 % 2022→2025, Lyon −13.5 %, Marseille +0 %, France −4 %). Each sale is
# brought to `reference_year` euros with factor(Y) = avg(index, ref) / avg(index,
# Y), using the most local Notaires-INSEE series INSEE publishes, by dwelling
# type. Values are fetched live (ingest.fetch_price_index_annual); series
# verified 2026-10-19 against the BDM dataflow IPLA-IPLNA-2015 (raw series).
# Agglomeration series (A_69123 « Agglomération de Lyon », A_13055 Marseille,
# Lille houses) cover the urban area, not only the central commune.
PRICE_INDEX_IDBANKS = {
    # geography: (Appartement idbank, Maison idbank). A type-specific pair is
    # used only when both series exist for the same geography.
    "paris": ("010567012", "010567012"),          # Paris: flats only (no houses series)
    "d92": ("010567032", "010567036"),             # Hauts-de-Seine
    "d93": ("010567038", "010567042"),             # Seine-Saint-Denis
    "d94": ("010567044", "010567048"),             # Val-de-Marne
    # Agglomerations publish one dwelling type only; it is used for both types.
    # Mixing a local flats series with a regional houses series would move
    # houses against flats by the city-vs-region gap (Lyon: −13.5 % vs −4 %
    # 2022→2025), although within a region the two types moved alike.
    "agglo_lyon": ("010567010", "010567010"),      # Agglomération de Lyon, flats
    "agglo_marseille": ("010567006", "010567006"),  # Agglomération de Marseille, flats
    "agglo_lille": ("010567008", "010567008"),     # Agglomération de Lille, houses
    "auvergne_rhone_alpes": ("010567128", "010567132"),
    "paca": ("010567110", "010567114"),
    "nord_pas_de_calais": ("010567098", "010567102"),
    "province": ("010567062", "010567074"),        # default outside Île-de-France
}
_ARA_DEPS = {"01", "03", "07", "15", "26", "38", "42", "43", "63", "69", "73", "74"}
_PACA_DEPS = {"04", "05", "06", "13", "83", "84"}


def price_index_geography(cfg) -> str:
    """Key into PRICE_INDEX_IDBANKS for a commune (most local series first)."""
    dep = cfg.departement
    if dep == "75":
        return "paris"
    if dep in ("92", "93", "94"):
        return "d" + dep
    if cfg.insee_code in LYON_METROPOLE_INSEE:
        return "agglo_lyon"
    if cfg.insee_code == "13055":
        return "agglo_marseille"
    if cfg.insee_code in LILLE_AGGLO_INSEE:
        return "agglo_lille"
    if dep in _ARA_DEPS:
        return "auvergne_rhone_alpes"
    if dep in _PACA_DEPS:
        return "paca"
    if dep in ("59", "62"):
        return "nord_pas_de_calais"
    return "province"


# Communes of the Lille agglomeration among those modelled (Lille ring + Roubaix/Tourcoing).
LILLE_AGGLO_INSEE = {"59350", "59512", "59599"} | {c for c, _, _ in LILLE_PREMIERE_COURONNE}


# Land-model parameters.
# Non-residential buildings (docs/research/nonres-valuation-2025.md §2-§5).
# Cost per gross m² as a ratio to the commune's collective-housing cost
# (construction_cost_eur_m2): business types are HT (firms recover VAT),
# annexes TTC; ratios from the inner-ring anchored figures (shed 600 / 2 400…),
# stable across the four calibrated areas within ±0.02. ±25 % uncertainty.
# Economic life (years) and residual floor replace the housing 80 y / 25 %.
# "residential" covers housing and anything unclassified (cfg values apply).
BUILDING_TYPES = {
    #               cost ratio, life, floor, valuation, land
    "residential": (1.000, None, None, "residual", None),
    "office":      (0.825, 60, 0.20, "residual", None),
    "religious":   (1.000, None, None, "residual", None),
    "shed":        (0.250, 40, 0.15, "drc", "activity"),
    "workshop":    (0.354, 40, 0.15, "drc", "activity"),
    "retail_box":  (0.467, 40, 0.15, "drc", "activity"),
    "agri_shed":   (0.073, 30, 0.10, "drc", "activity"),
    "greenhouse":  (0.081, 25, 0.10, "drc", "activity"),
    "sports":      (1.033, 50, 0.20, "drc", "residential"),
    "annex":       (0.227, 50, 0.20, "drc", "residential"),
}
# Current-tax baseline calibrated by category (docs/research/
# tfpb-baseline-calibration.md). Each commune's TFPB base is split into
# industrial establishments (art. 1499), professional premises (RVLLP) and
# housing + other, from REI aggregates; the produit is shared between the three
# groups in those proportions, then by floor area within each group.
#   industrial base = WC75 / (commune + département TFPB rate 2020)   [LFI 2021 art. 29]
#   professional base = PRO_CFE_FACTOR × CFE gross base of professional premises
#                       (T29_1, else T29 − X503) × PRO_UNDERCOUNT_SCALE
# CFE is an occupier tax: vacant premises and non-CFE occupiers drop out, so
# the scale corrects the undercount. Per-m² weights are capped relative to
# housing so a single plant's base cannot load every shed in the commune.
# Decomposition, first step (estimate.revalued_tax): housing's share of today's
# tax re-weighted by (market value per m²)^elasticity, within the commune's
# housing amount (the RVLLH neutralises each commune's housing base, LF 2020
# art. 146 V.B). Rents rise less than prices: gross yields fall from 6.3 % to
# 5.2 % as prices rise from about €1,600 to €3,900/m² (Chapelle & Eyméoud,
# PLOS ONE 2022, table 6), a rent-to-price elasticity of about 0.8. The IPP
# (rapport 29, 2020) assumes 1 within a commune. Gemini's 0.55 had no source.
# See docs/research/revaluation-2026-11.
REVALUATION = {
    "rent_price_elasticity": 0.8,
}

BASELINE_MODEL = {
    "rei_year": 2025,
    "rates_year": 2020,
    "rhone_2014_fb_rate": 11.03,         # Métropole de Lyon communes (art. 29 III A 2)
    "pro_cfe_factor": 0.5,               # TFPB base = VL × 50 % (CGI 1388); CFE = VL
    # The CFE proxy captures ~40 % of the professional TFPB base nationally
    # (8.6 % vs the Cour des comptes' 22 % of receipts, Les taxes foncières,
    # 2023): vacancy and non-CFE occupiers. Central 2.5 calibrates it to the
    # national figure. The published alternative is set below (alt_source).
    "pro_undercount_scale": 2.5,
    # Published alternative to the central case: the local share implied by the
    # 2017 taxe d'habitation (§9.5), professional = 1 − housing₂₀₁₇ − 2 × the
    # 2025 industrial share (industrial values were halved in 2021). Where the
    # 2017 figure is missing, the raw CFE proxy (scale below) stands in.
    "alt_source": "th2017",
    "pro_undercount_scale_low": 1.0,     # fallback alternative (raw proxy)
    "max_weight_ratio": 5.0,             # per-m² tax vs housing, industrial and pro
    "max_targeted_share": 0.75,          # sanity bound on industrial + pro
}

LAND_MODEL = {
    # AU (à urbaniser) discount vs fully-serviced U / AUc land. AU "fermée/
    # stricte" is development-deferred; pricing it at full U value overstates it
    # (Gemini review's main flag). AUc (open) ≈ U; AU/AUs (strict) discounted.
    "au_open_factor": 1.0,
    "au_strict_factor": 0.55,
    # Minimum clean terrain-à-bâtir sales for a *cell*-level constructible €/m²;
    # below this we shrink toward / fall back to the commune median.
    "min_tab_sales_cell": 8,
    "min_tab_sales_commune": 5,
    # Building-less urban land counts as open space or business land when BD
    # TOPO covers at least this share of it with that use (land_use.vacant_use).
    "land_use_cover_threshold": 0.5,
    # Fallback buffer (m) around buildings to call a parcel constructible where
    # GPU has no coverage (RNU communes / uncovered slivers).
    "rnu_building_buffer_m": 25.0,
}

# Site value of built land (estimate.site_value_land, METHODOLOGY §3.4).
# An LVT taxes land as if vacant at its permitted use, not at the density that
# happens to stand on it. Within each IRIS the residual land of parcels valued
# by the residual is pooled and shared again in proportion to
#     plot area × density ** density_elasticity,
#     density = max(own floor-area ratio, reference ratio of its zone),
# a standard land value per m² of plot adjusted for the density the zone
# typically allows (or the parcel's own, if denser: lawful existing use, as in
# Denmark), as German Bodenrichtwerte are.
# Land is in proportion to plot area, as Baden-Württemberg's land tax, NSW and
# the Welsh studies price it (zone €/m² × area). Vacant house plots sell for
# less than proportionally more as they grow (EPTB: 0.3–0.45 % per 1 %), but a
# concave curve applied to every parcel would move land from the large plots of
# blocks to small house plots; it would belong within house plots only, which
# is not modelled (METHODOLOGY §6).
SITE_VALUE = {
    # Land per m² of plot against floor-area ratio: German residential
    # conversion coefficients (WertR 2006 Anl. 11) imply 0.45–0.54.
    "density_elasticity": 0.5,
    # Permitted use (decision of 2026-11-11): every built plot at its zone's
    # reference density, whatever stands on it. "max_own" restores the earlier
    # rule, max(own floor-area ratio, reference), which lent a plot built
    # above its zone's density its own: a trace of current use.
    "density_rule": "zone",
    # Reference density: this quantile of the realised floor-area ratio of the
    # pooled parcels in the same PLU zone label (permitted density is not open
    # data in structured form; the typical upper end of what was built stands in).
    "ref_density_quantile": 0.75,
    # Zone labels with fewer pooled parcels fall back to the zone type (U, AU…),
    # then to the commune.
    "min_zone_parcels": 20,
    # Plot areas above this quantile of the commune's pooled parcels are capped
    # (parks of horizontal copropriétés, estates with farmland attached).
    "plot_cap_quantile": 0.99,
    # A non-residential plot above that cap (airport terminal, hospital,
    # shopping centre, office campus) stays out of its IRIS's pool and is valued
    # as building-less land of its size, zone and use beside it would be: the
    # IRIS's rate on its whole effective area, × activity_land_ratio on business
    # land ("rate"). Pooled ("pooled", the rule until 2026-12-24), it weighed as
    # a plot at the cap and the rest of its land value fell on its neighbours,
    # built and vacant: beside Brest airport's terminal, vacant land came out at
    # 1 300 €/m², ten times the commune's. The cap was meant for the parks of
    # residential estates, which stay pooled.
    "large_sites": "rate",
    # Surplus land: on a parcel (built or vacant) of a house-scale zone, plot
    # area beyond this multiple of the zone's median plot (it could be split
    # into that many typical plots) counts at surplus_plot_weight. Vacant plot
    # prices rise far less than in proportion to size (EPTB: elasticity 0.11
    # at 2 000 m²), and in DVF house sales an extra m² of garden is worth
    # 0.14–0.27 of a building-plot m² (Lyon, Montreuil, Aulnay, Ormesson).
    "surplus_plot_multiple": 2.0,
    "surplus_plot_weight": 0.25,
    # ...in house-scale zones only: those evidence (EPTB covers single-house
    # plots; German size coefficients apply to one- and two-family land). In a
    # denser zone a large plot carries a large building and keeps its full area.
    # Model floor-area ratio (BD TOPO gross floor ÷ plot): individual-housing
    # zones run 0.2–0.9 (Lyon URi1a 0.93, Villeurbanne 0.78, Cahors Ub 0.47),
    # mixed and collective zones 1.4–6.6.
    "surplus_max_ref_far": 1.0,
    # Building-less land (estimate.vacant_site_value) is valued like built land
    # of its IRIS and zone. A building-less parcel smaller than this fraction of
    # its zone's median built plot (strips, passages, leftover corners) cannot
    # carry a building on its own: it counts at surplus_plot_weight, as garden
    # ground does.
    "vacant_sliver_fraction": 0.25,
    # A large site is development land: when it is developed, part of it goes
    # to roads, public space and facilities. Share of the gross area that stays
    # building land, applied to house-scale land (built or vacant) beyond
    # subdivision_threshold_m2 and to the whole of a building-less site in a
    # to-be-urbanised (AU) zone (greenfield, no frontage; roads deducted once).
    # In denser U zones a large plot carries one large building and keeps its
    # full area. In
    # collective-housing blocks roads alone take 7–29 % (Institut Paris Région,
    # Référentiel de densités et de formes urbaines); a scheme that builds all
    # of its roads sits at the top of that range: 25 % deducted. A labelled
    # assumption: no French national ratio was found. (Named au_net_share in
    # PR #84, when it applied to AU land only.)
    "development_net_share": 0.75,
    # Size above which house-scale land (built or vacant) is priced as a
    # subdivision site rather than as one house plot: between
    # surplus_plot_multiple × the zone's median plot and this threshold, extra
    # area counts at surplus_plot_weight (garden ground: EPTB, households'
    # purchases of building plots, size elasticity 0.11 at 2 000 m²; DVF
    # gardens 0.14–0.27); beyond it at development_net_share (a developer's
    # lotissement of several plots with its own access road). 5 000 m² is about
    # 6–10 typical house plots: a labelled assumption, not a sourced figure.
    # Where surplus_plot_multiple × the zone's median plot exceeds it, there is
    # no garden band. Built plots are capped at plot_cap_quantile first, so
    # above the commune's 99th-percentile plot built and vacant land part.
    # None: no threshold, the garden weight throughout (runs before PR #85).
    "subdivision_threshold_m2": 5000.0,
}

# Current-tax (FB baseline) VLC-proxy sensitivity weights — OFF by default.
# The published baseline distributes the FB produit by floor area only (size is
# the dominant VLC driver). These relative per-m² weights are a *labelled
# sensitivity* to show how a category-differentiated baseline (professionnel m²
# carry more VLC than housing m², esp. post-2017 revision) would shift the
# winners/losers — pass to estimate.current_tax(category_weights=...). NOT a
# measurement: the levels are illustrative, not grounded in per-commune VLC.
# Do NOT tilt toward market value (would erase the 1970 base's real regressivity).
CATEGORY_VLC_WEIGHTS_SENSITIVITY = {
    "maison": 1.0, "appartement": 1.0, "immeuble_collectif": 1.0,
    "commerce": 1.8, "industriel": 1.4, "dependance": 0.5, "terrain_nu": 0.0,
}


def model_label(cfg) -> str:
    """The reform modelled, as the exports name it."""
    r = getattr(cfg, "split_rate_ratio", None)
    return "land_only" if r is None else f"split_rate:{r}"


# Sensitivity of the land-only tax (export_web.build_headline_sensitivity):
# building values ± this share, which moves the land residual of built
# parcels in each IRIS. It spans the construction-cost research's plausible
# ranges (about −10 % to +17 % around the central costs) and the habitable ÷
# gross ratio (±0.05, about ±7 % of building value). Under a land-only tax a
# uniform rescaling of land changes no bill, so the split-rate model's
# "land share ±10 points" band would show no uncertainty at all.
BUILDING_COST_BAND = 0.20


def slug_of(cfg) -> str:
    """Output stem for any config-like object (tests pass lightweight fakes)."""
    return getattr(cfg, "slug", None) or cfg.name.lower().replace(" ", "")


def data_codes_of(cfg) -> tuple:
    """Data INSEE codes for any config-like object (see CommuneConfig.data_codes)."""
    return getattr(cfg, "data_codes", None) or (cfg.insee_code,)


# INSEE codes of the Métropole de Lyon (Lyon, Villeurbanne and the 57-commune
# ring): where the Métropole's own property counts as on its territory
# (exemptions._in_territory).
LYON_METROPOLE_INSEE = frozenset(
    {"69123", "69266"} | {COMMUNES[k].insee_code for k in LYON_METROPOLE_KEYS})
