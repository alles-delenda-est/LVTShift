"""
Ingest: downloads and prepares the open-data inputs for one commune.

Run from a machine with normal internet access (data.gouv.fr, IGN,
ADEME, INSEE). Each function returns a DataFrame shaped for estimate.py.
Heavier geo steps (parcel-building spatial join) need geopandas.

NOTE: endpoints verified June 2026; they occasionally move. Each
function prints the URL it hits so failures are easy to diagnose.
"""

import gzip
import hashlib
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import http.client
import urllib.request
import zipfile
import zlib
from pathlib import Path

import pandas as pd

from config import DATA_SOURCES as SRC, data_codes_of

# Projected CRS for all metric work (areas, spatial joins): RGF93 / Lambert-93,
# the French national grid. DVF/cadastre arrive in WGS84 (EPSG:4326).
CRS_METRIC = 2154
CRS_WGS84 = 4326

# Departments excluded from the open DVF dataset: Alsace-Moselle records sales in
# the Livre Foncier (German-law registry), not the DGFiP DVF files. Any commune
# here cannot be valued by the DVF-hedonic method. See preflight.ALSACE_MOSELLE.
ALSACE_MOSELLE_DEPTS = {"57", "67", "68"}


class IngestUnavailable(RuntimeError):
    """A required open-data source is unavailable for this commune.

    `source` names the dataset; `analysis` is a plain-language reason. Raised
    instead of a cryptic downstream error so the driver can detect, signal, and
    register the failure rather than crash opaquely.
    """

    def __init__(self, source: str, analysis: str):
        self.source = source
        self.analysis = analysis
        super().__init__(f"{source} unavailable: {analysis}")


# Optional on-disk download cache (set LVTFR_CACHE_DIR, or run_commune
# --cache-dir). Keyed by a hash of the URL; holds raw public open-data bytes
# only. Makes a 180-commune batch resumable and re-runs reproducible. Off by
# default so a one-off run always sees the live sources.
CACHE_DIR = os.environ.get("LVTFR_CACHE_DIR") or None

# Transient failures worth retrying (rate limits, gateway hiccups).
_RETRY_HTTP = {429, 500, 502, 503, 504}


def _get(url: str, timeout: int = 180, retries: int = 5) -> bytes:
    """GET with an optional disk cache and exponential-backoff retries.

    HTTP 404 is never retried (a missing file is a real answer: e.g. a DVF year
    not yet published). Only successful responses are cached.
    """
    cache = None
    if CACHE_DIR:
        cache = Path(CACHE_DIR) / hashlib.sha256(url.encode()).hexdigest()
        if cache.exists():
            return cache.read_bytes()
    print(f"  GET {url[:120]}{'...' if len(url) > 120 else ''}")
    body = _download(url, timeout, retries)[0]
    if cache is not None and _cacheable(body):
        _store(cache, body)
    return body


def _download(url: str, timeout: int = 180, retries: int = 5,
              headers: dict | None = None, method: str = "GET",
              max_bytes: int | None = None) -> tuple:
    """(body, status, headers) of one request, with exponential-backoff retries.
    With max_bytes, at most one byte more is read: enough to see it is too long."""
    req = urllib.request.Request(url, method=method, headers={
        "User-Agent": "lvtshift-fr/0.1", **(headers or {})})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read() if max_bytes is None else r.read(max_bytes + 1)
                if max_bytes is not None and len(body) <= max_bytes and r.length:
                    # a limited read does not itself signal a cut-off transfer
                    raise http.client.IncompleteRead(body, r.length)
                return body, r.status, r.headers
        except urllib.error.HTTPError as e:
            if e.code not in _RETRY_HTTP or attempt == retries:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError,
                http.client.IncompleteRead):      # a transfer cut off mid-body
            if attempt == retries:
                raise
        wait = 2 ** attempt * 5
        print(f"  [retry {attempt + 1}/{retries} in {wait}s] {url[:80]}")
        time.sleep(wait)


def _store(cache: Path, body: bytes) -> None:
    cache.parent.mkdir(parents=True, exist_ok=True)
    # per-process temp name: parallel batch workers may fetch the same URL
    tmp = cache.with_suffix(f".{os.getpid()}.part")
    tmp.write_bytes(body)
    try:
        tmp.replace(cache)   # atomic: a crashed run never leaves a torn file
    except OSError:          # Windows: another worker holds the file open
        tmp.unlink(missing_ok=True)


class _RemoteFile(io.RawIOBase):
    """Read-only, seekable view of a remote file through HTTP range requests,
    so zipfile can read one member of a large archive without downloading it."""

    def __init__(self, url: str):
        self.url, self.pos = url, 0
        size = _download(url, method="HEAD")[2].get("Content-Length")
        if size is None:
            raise RuntimeError(f"no file size given for {url[:80]}")
        self.size = int(size)

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=io.SEEK_SET):
        self.pos = {io.SEEK_SET: 0, io.SEEK_CUR: self.pos,
                    io.SEEK_END: self.size}[whence] + offset
        return self.pos

    def readinto(self, buf):
        if self.pos >= self.size or not len(buf):
            return 0
        end = min(self.pos + len(buf), self.size) - 1
        data, status, _ = _download(
            self.url, headers={"Range": f"bytes={self.pos}-{end}"},
            max_bytes=end - self.pos + 1)
        # a server that ignores Range answers 200 with the whole (large) file
        if status != 206 or len(data) != end - self.pos + 1:
            raise RuntimeError(f"range request not honoured by {self.url[:80]}")
        buf[:len(data)] = data
        self.pos += len(data)
        return len(data)


# The largest member read is about 70 MB (Nord): refuse anything far beyond that.
_MAX_MEMBER_BYTES = 500_000_000


def _get_zip_member(url: str, member: str) -> bytes:
    """One member of a remote zip, cached like a download of its own. zipfile
    checks the member's CRC, so a truncated read raises instead of returning."""
    cache = None
    if CACHE_DIR:
        cache = Path(CACHE_DIR) / hashlib.sha256(f"{url}#{member}".encode()).hexdigest()
        if cache.exists():
            return cache.read_bytes()
    print(f"  GET {url.rsplit('/', 1)[-1]} # {member}")
    with zipfile.ZipFile(io.BufferedReader(_RemoteFile(url), 4 << 20)) as z:
        if z.getinfo(member).file_size > _MAX_MEMBER_BYTES:
            raise RuntimeError(f"{member} is unexpectedly large")
        body = z.read(member)
    if cache is not None and body:
        _store(cache, body)
    return body


def _cacheable(body: bytes) -> bool:
    """Only cache a body that is plausibly the real payload.

    A 200 can still carry a WFS ExceptionReport, a maintenance HTML page or a
    truncated archive; caching one would silently replay it on every later run.
    Such bodies are returned (the caller fails loudly on them) but never cached.
    """
    if not body:
        return False
    head = body[:512].lstrip().lower()
    if head.startswith(b"# help"):              # a server metrics page, not data
        return False
    if head.startswith(b"<") and (b"exception" in body[:4096].lower()
                                  or head.startswith((b"<!doctype html", b"<html"))):
        return False
    try:
        if body[:2] == b"\x1f\x8b":            # gzip
            gzip.decompress(body)
        elif body[:2] == b"PK":
            with zipfile.ZipFile(io.BytesIO(body)) as z:
                return z.testzip() is None
        elif head[:1] in (b"{", b"["):
            json.loads(body)
    except Exception:
        return False
    return True


def _sub_cfg(cfg, code: str):
    """A shallow copy of cfg pointed at one data code (an arrondissement)."""
    import copy
    sub = copy.copy(cfg)
    sub.insee_code = code
    sub.sub_codes = ()
    return sub


def _by_code(parcels: pd.DataFrame) -> dict:
    """Split a parcel frame by the data code its idpar starts with (5 chars)."""
    return {code: grp for code, grp in parcels.groupby(parcels["idpar"].str[:5])}


# ------------------------------------------------------------------ #
def fetch_dvf(cfg) -> pd.DataFrame:
    """Etalab geolocated DVF, per-commune CSVs pooled over cfg.dvf_years.

    Cleaning applied (document every drop in the methods note):
      - keep nature_mutation == 'Vente'
      - keep type_local in (Maison, Appartement); TAB kept separately
      - aggregate multi-row mutations (same id_mutation) by summing the
        Maison/Appartement surfaces against the mutation's full price.
        KNOWN BIAS (see METHODOLOGY §6): annex locals (Dépendance) and
        rows outside the commune are excluded from the surface sum but
        their value stays in the price, so €/m² is overstated for
        mutations bundling annexes or spanning communes. The percentile
        trim catches extremes, not the systematic middle.
      - drop price or surface nulls; trim 1st/99th pctile of €/m²
    """
    frames = []
    for code in data_codes_of(cfg):      # arrondissements for Paris / Lyon
        for y in cfg.dvf_years:
            url = SRC["dvf"].format(year=y, dep=cfg.departement, insee=code)
            try:
                frames.append(pd.read_csv(io.BytesIO(_get(url)), low_memory=False))
            except urllib.error.HTTPError as e:
                if e.code != 404:   # only "not published (yet)" may be skipped;
                    raise           # a 429/5xx must fail loudly, not drop a year
                print(f"  [skip {code} {y}] {e}")
    if not frames:
        if cfg.departement in ALSACE_MOSELLE_DEPTS:
            raise IngestUnavailable(
                "DVF",
                f"Alsace-Moselle (dépt {cfg.departement}) : ventes enregistrées au "
                "Livre Foncier, absentes du DVF ouvert — commune non modélisable "
                "par la méthode hédonique DVF.")
        raise IngestUnavailable(
            "DVF",
            f"aucun fichier DVF pour {cfg.insee_code} sur "
            f"{cfg.dvf_years[0]}–{cfg.dvf_years[-1]} (vérifier l'INSEE / le chemin).")
    d = pd.concat(frames, ignore_index=True)

    d = d[d["nature_mutation"] == "Vente"].copy()
    # one row per (mutation, local); aggregate to mutation level
    keep = d["type_local"].isin(["Maison", "Appartement"])
    sales = (d[keep]
             .groupby("id_mutation")
             .agg(price=("valeur_fonciere", "first"),
                  floor_area_m2=("surface_reelle_bati", "sum"),
                  type_local=("type_local", lambda s: s.mode().iat[0]),
                  year=("date_mutation", lambda s: pd.to_datetime(s.iloc[0]).year),
                  lat=("latitude", "mean"), lon=("longitude", "mean"))
             .reset_index())
    ppm2 = sales.price / sales.floor_area_m2
    lo, hi = ppm2.quantile([0.01, 0.99])
    sales = sales[(ppm2 > lo) & (ppm2 < hi)]

    # terrains à bâtir / vacant land sales kept for the land-price floor
    tab = d[d["type_local"].isna() & (d["nature_culture"].notna())]
    return sales, tab


# ------------------------------------------------------------------ #
def fetch_parcels(cfg) -> pd.DataFrame:
    """Etalab cadastre parcel polygons (geojson.gz) -> idpar, area, geometry."""
    rows = []
    for code in data_codes_of(cfg):      # arrondissements for Paris / Lyon
        url = SRC["cadastre_parcelles"].format(dep=cfg.departement, insee=code)
        gj = json.loads(gzip.decompress(_get(url)))
        rows += [{
            "idpar": f["properties"]["id"],
            "parcel_area_m2": f["properties"].get("contenance"),
            "geometry": f["geometry"],          # keep raw; geopandas later
        } for f in gj["features"]]
    df = pd.DataFrame(rows)
    # idpar is national-unique; a duplicate would double-count a parcel's tax
    dup = int(df["idpar"].duplicated().sum())
    if dup:
        print(f"  [{cfg.name}] dropping {dup} duplicate parcel ids")
        df = df.drop_duplicates("idpar")
    return df


# ------------------------------------------------------------------ #
def parcels_to_gdf(parcels: pd.DataFrame):
    """Raw cadastre frame (idpar, parcel_area_m2, geometry-as-geojson-dict)
    -> GeoDataFrame in Lambert-93 (metres). Etalab cadastre is WGS84."""
    import geopandas as gpd
    from shapely.geometry import shape

    geoms = [shape(g) for g in parcels["geometry"]]
    g = gpd.GeoDataFrame(
        parcels.drop(columns=["geometry"]).copy(),
        geometry=geoms, crs=CRS_WGS84)
    return g.to_crs(CRS_METRIC)


def _wfs_features(typename: str, bbox_2154, page: int = 5000,
                  paginate: bool = True, _depth: int = 0) -> list:
    """All features of a Géoplateforme WFS layer intersecting a Lambert-93 bbox.

    Paginates the WFS (server caps a page at 5000). Geometry is requested
    directly in EPSG:2154 so areas/joins are metric with no reprojection.
    Used for both BD TOPO buildings and GPU zoning. Returns GeoJSON features.
    """
    minx, miny, maxx, maxy = bbox_2154
    feats, start = [], 0
    while True:
        if start and not paginate:
            # Unkeyed layer (zone_urba) with a full first page: STARTINDEX would
            # fail, and stopping would silently truncate. Split the bbox into
            # quadrants instead and de-duplicate features seen in several.
            if maxx - minx < 50 or _depth >= 6:
                raise RuntimeError(f"{typename}: >{page} features in one tile "
                                   f"after {_depth} splits; refusing to subdivide further")
            midx, midy = (minx + maxx) / 2, (miny + maxy) / 2
            print(f"  [wfs] {typename}: page full, splitting bbox into 4 tiles")
            seen, out = set(), []
            for q in [(minx, miny, midx, midy), (midx, miny, maxx, midy),
                      (minx, midy, midx, maxy), (midx, midy, maxx, maxy)]:
                for f in _wfs_features(typename, q, page, paginate=False,
                                       _depth=_depth + 1):
                    k = json.dumps([f.get("geometry"), f.get("properties")], sort_keys=True)
                    if k not in seen:
                        seen.add(k)
                        out.append(f)
            return out
        params = {
            "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature",
            "TYPENAMES": typename,
            "OUTPUTFORMAT": "application/json",
            "SRSNAME": "EPSG:2154",
            "BBOX": f"{minx},{miny},{maxx},{maxy},urn:ogc:def:crs:EPSG::2154",
            "COUNT": page,
        }
        # STARTINDEX forces a sort the server can only do on a keyed layer
        # (zone_urba has no PK). Single-page layers therefore omit it; layers
        # that need a 2nd page (batiment, keyed) only paginate from page 2.
        if start:
            params["STARTINDEX"] = start
        batch = _wfs_json(f"{SRC['bdtopo_wfs']}?{urllib.parse.urlencode(params)}"
                          ).get("features", [])
        feats.extend(batch)
        if len(batch) < page:
            break
        start += page
    return feats


def _wfs_json(url: str, attempts: int = 4) -> dict:
    """A WFS GetFeature response as JSON. The Géoplateforme now and then
    answers 200 with something else (a server metrics page was seen,
    2026-11-24): such a body is evicted from the cache and fetched again after
    a pause; after `attempts` tries the error is raised."""
    for k in range(attempts):
        body = _get(url)
        try:
            return json.loads(body)
        except ValueError:
            _evict_cache(url)
            if k == attempts - 1:
                raise
            print(f"  [non-JSON WFS reply, retry {k + 1}/{attempts - 1}] {url[:80]}")
            time.sleep(5 * 2 ** k)
    raise AssertionError("unreachable")


def fetch_buildings(cfg, parcels: pd.DataFrame) -> pd.DataFrame:
    """Per-data-code wrapper: Paris/Lyon are fetched one arrondissement bbox
    at a time (a whole-city bbox is huge and drags in the neighbours), then
    concatenated. Ordinary communes go straight through. See _fetch_buildings_one."""
    return _per_code(_fetch_buildings_one, cfg, parcels)


def _fetch_buildings_one(cfg, parcels: pd.DataFrame) -> pd.DataFrame:
    """BD TOPO V3 'batiment' for the commune, joined to cadastre parcels.

    Replaces the old BDNB path: the IGN Géoplateforme WFS exposes the same
    MAJIC-derived attributes per building with no bulk download. Each building
    is assigned to the parcel its centroid falls in (the cadastre we already
    fetched), then mapped to the schema estimate.improvement_value expects:

        idpar, footprint_m2, n_levels, height_m, year_built, usage
        (+ nature, construction_legere — storey imputation;
           n_dwellings, ff_match — category derivation & QA)

    The WFS bbox spans the whole commune (and a sliver of neighbours); the
    spatial join to this commune's parcels drops anything off-commune.
    """
    import geopandas as gpd

    pg = parcels_to_gdf(parcels)[["idpar", "geometry"]]
    feats = _wfs_features("BDTOPO_V3:batiment", pg.total_bounds)
    if not feats:
        raise RuntimeError(
            f"BD TOPO returned no buildings for {cfg.name} "
            f"({cfg.insee_code}); check the WFS endpoint / bbox.")

    keep = ["geometry", "nombre_d_etages", "hauteur", "date_d_apparition",
            "usage_1", "nombre_de_logements", "appariement_fichiers_fonciers",
            "nature", "construction_legere", "usage_2"]
    bg = gpd.GeoDataFrame.from_features(feats, crs=CRS_METRIC)
    bg = bg[[c for c in keep if c in bg.columns]].copy()
    bg["bld_footprint_m2"] = bg.geometry.area

    # Area-weighted intersection join (not centroid): a building straddling a
    # parcel boundary contributes its *overlapping* footprint to EACH parcel,
    # so improvement value follows the land. Drops sliver overlaps from
    # imperfect cadastre/BD-TOPO alignment (<5 m²).
    inter = gpd.overlay(bg, pg, how="intersection", keep_geom_type=True)
    inter["footprint_m2"] = inter.geometry.area
    inter = inter[inter["footprint_m2"] >= 5.0].copy()
    share = (inter["footprint_m2"] / inter["bld_footprint_m2"]).clip(upper=1.0)

    year = pd.to_datetime(inter.get("date_d_apparition"), errors="coerce",
                          utc=True, format="ISO8601")
    out = pd.DataFrame({
        "idpar": inter["idpar"].values,
        "footprint_m2": inter["footprint_m2"].values,
        "n_levels": pd.to_numeric(inter.get("nombre_d_etages"), errors="coerce").values,
        "height_m": pd.to_numeric(inter.get("hauteur"), errors="coerce").values,
        "year_built": year.dt.year.values,
        "usage": inter.get("usage_1").values,
        # shed / greenhouse / light-structure signals for storey imputation
        "nature": (inter["nature"] if "nature" in inter.columns
                   else pd.Series(None, index=inter.index)).values,
        "construction_legere": (inter["construction_legere"]
                                if "construction_legere" in inter.columns
                                else pd.Series(False, index=inter.index)).values,
        # secondary use: shops below flats (current-tax baseline)
        "usage_2": (inter["usage_2"] if "usage_2" in inter.columns
                    else pd.Series(None, index=inter.index)).values,
        # dwellings area-weighted so a shared building isn't double-counted
        "n_dwellings": (pd.to_numeric(inter.get("nombre_de_logements"),
                                      errors="coerce") * share).values,
        "ff_match": inter.get("appariement_fichiers_fonciers").values,
    })
    print(f"  [{cfg.name}] {len(bg)} BD TOPO buildings -> {len(out)} parcel "
          f"pieces on {out['idpar'].nunique()} parcels (area-weighted join)")
    return out


def _per_code(fn, cfg, parcels: pd.DataFrame) -> pd.DataFrame:
    """Apply a single-bbox fetcher per data code and concatenate the results.

    Each arrondissement's parcels are joined only against features fetched for
    that arrondissement's bbox, so a building on a boundary is credited to the
    parcels it actually overlaps — never twice.
    """
    codes = data_codes_of(cfg)
    if len(codes) == 1:
        return fn(cfg, parcels)
    groups = _by_code(parcels)
    missing = set(codes) - set(groups)
    if missing:
        print(f"  [{cfg.name}] no parcels for data codes {sorted(missing)}")
    return pd.concat([fn(_sub_cfg(cfg, c), groups[c]) for c in codes if c in groups],
                     ignore_index=True)


def fetch_tax_file_year(cfg, parcels: pd.DataFrame) -> pd.DataFrame:
    """Construction year of each parcel's housing, from the tax files -> idpar,
    year_built_tax.

    The BDNB (CSTB) publishes, per building group, the construction year held in
    the fichiers fonciers and the cadastral parcels the group stands on. It dates
    over 99 % of residential groups, where the energy certificates (DPE) reach
    about one built parcel in ten. A parcel with several groups takes their
    median year, each weighted by its dwellings.

    Only housing groups count (a residential use, or at least one dwelling).
    Raises IngestUnavailable if the archive cannot be read or no parcel matches:
    a silent fallback would publish a commune under another rule than the rest.
    """
    url = SRC["bdnb_departement_zip"].format(dep=cfg.departement.lower())
    try:
        year, link = (_get_zip_member(url, f"csv/{t}.csv") for t in (
            "batiment_groupe_ffo_bat", "rel_batiment_groupe_parcelle"))
        year = pd.read_csv(io.BytesIO(year), sep=";", usecols=[
            "batiment_groupe_id", "annee_construction", "usage_niveau_1_txt", "nb_log"])
        link = pd.read_csv(io.BytesIO(link), sep=";", dtype=str,
                           usecols=["batiment_groupe_id", "parcelle_id"])
    except (OSError, RuntimeError, KeyError, ValueError, zipfile.BadZipFile,
            zlib.error, http.client.HTTPException) as exc:   # ValueError: a column has moved
        raise IngestUnavailable("BDNB construction years",
                                f"department {cfg.departement}: {exc}") from exc
    link = link[link["parcelle_id"].isin(parcels["idpar"])]
    out = tax_file_year_per_parcel(link.merge(year, on="batiment_groupe_id"))
    if out.empty:
        raise IngestUnavailable("BDNB construction years",
                                f"no dated housing on the parcels of {cfg.name}")
    print(f"  [{cfg.name}] BDNB: tax-file construction year on {len(out)} parcels "
          f"(median {out['year_built_tax'].median():.0f})")
    return out


def tax_file_year_per_parcel(groups: pd.DataFrame) -> pd.DataFrame:
    """Dwelling-weighted median construction year per parcel -> idpar,
    year_built_tax. `groups`: one row per building group and parcel, columns
    parcelle_id, annee_construction, usage_niveau_1_txt, nb_log."""
    g = groups.copy()
    g["year"] = pd.to_numeric(g["annee_construction"], errors="coerce")
    g["n"] = pd.to_numeric(g["nb_log"], errors="coerce").fillna(0)
    housing = g["usage_niveau_1_txt"].fillna("").str.startswith("Résidentiel") | g["n"].gt(0)
    # outside this range the field holds a typing error, not a year
    g = g[housing & g["year"].between(1000, 2100)]
    g = g.assign(n=g["n"].clip(lower=1)).sort_values(["parcelle_id", "year"])
    cum = g.groupby("parcelle_id")["n"].cumsum()
    total = g.groupby("parcelle_id")["n"].transform("sum")
    first = g[cum >= total / 2].drop_duplicates("parcelle_id")
    return (first[["parcelle_id", "year"]].reset_index(drop=True)
            .rename(columns={"parcelle_id": "idpar", "year": "year_built_tax"}))


# DPE construction-period band -> representative build year (band midpoint).
# Standard French eras. "avant 1948" -> 1930: anything ≤1945 is age≥80 and hits
# the depreciation floor anyway, so the exact value barely matters. The pre-2021
# bands are the published DPE categories.
DPE_PERIODE_TO_YEAR = {
    "avant 1948": 1930, "1948-1974": 1961, "1975-1977": 1976,
    "1978-1982": 1980, "1983-1988": 1985, "1989-2000": 1994,
    "2001-2005": 2003, "2006-2012": 2009, "2013-2021": 2017,
    "après 2021": 2022,
}


def fetch_dpe_parcel_year(cfg, parcels: pd.DataFrame) -> pd.DataFrame:
    """DPE construction period -> representative build year per parcel.

    BD TOPO's date_d_apparition is a database first-appearance date, not a build
    year, and is frequently null (100 % in Cahors). DPE carries the real
    construction *era* per dwelling, geolocated. We fetch every DPE for the
    commune, map the period band to a midpoint year, spatially join the points to
    parcels, and take the per-parcel median year. The pipeline uses this where
    present and falls back to BD TOPO / median-age imputation elsewhere.

    Returns (per_parcel, commune_median_year):
      * per_parcel: idpar, year_built_dpe — the parcel-specific era where DPEs fall.
      * commune_median_year: the dwelling-weighted median construction year for
        the commune, a data-driven fallback for parcels with no parcel-specific
        year (incl. non-residential and never-diagnosed) — far better than the
        all-NaN-year degeneracy (which collapses every built parcel onto the
        land-share clip when BD TOPO's year is null, as in Cahors).

    Residential only (DPE scope) — a documented selection bias; used as an
    improvement where present plus a commune fallback, not a complete source.
    """
    import geopandas as gpd

    # Paris/Lyon: DPEs are geocoded to the arrondissement, but a few hundred
    # carry the city code — query both; the spatial join keeps only points that
    # fall in this commune's parcels, so nothing is double-counted.
    codes = list(data_codes_of(cfg))
    if cfg.insee_code not in codes:
        codes.append(cfg.insee_code)
    rows = []
    for code in codes:
        q = urllib.parse.urlencode({
            "size": 10000, "select": "periode_construction,_geopoint",
            "qs": f'code_insee_ban:"{code}"',
        })
        url = f"{SRC['dpe_lines']}?{q}"
        while url:
            d = json.loads(_get(url))
            rows.extend(d.get("results", []))
            url = d.get("next")
    empty = pd.DataFrame(columns=["idpar", "year_built_dpe"])
    if not rows:
        print(f"  [{cfg.name}] DPE: no records; depreciation falls back to BD TOPO")
        return empty, None

    df = pd.DataFrame(rows)
    df["year"] = df["periode_construction"].map(DPE_PERIODE_TO_YEAR)
    df = df.dropna(subset=["year", "_geopoint"])
    if df.empty:
        return empty, None
    commune_median_year = int(round(df["year"].median()))

    latlon = df["_geopoint"].str.split(",", expand=True).astype(float)  # "lat,lon"
    pts = gpd.GeoDataFrame(
        df[["year"]],
        geometry=gpd.points_from_xy(latlon[1], latlon[0]), crs=CRS_WGS84
    ).to_crs(CRS_METRIC)

    pg = parcels_to_gdf(parcels)[["idpar", "geometry"]]
    j = gpd.sjoin(pts, pg, how="inner", predicate="within")
    out = (j.groupby("idpar")["year"].median().round().astype(int)
            .reset_index().rename(columns={"year": "year_built_dpe"}))
    print(f"  [{cfg.name}] DPE: {len(rows)} records -> year on {len(out)} parcels "
          f"({len(out) / max(len(pg), 1):.0%}); commune median era {commune_median_year}")
    return out, commune_median_year


# ------------------------------------------------------------------ #
def fetch_parcel_zoning(cfg, parcels: pd.DataFrame) -> pd.DataFrame:
    """Per-data-code wrapper: Paris/Lyon are fetched one arrondissement bbox
    at a time (a whole-city bbox is huge and drags in the neighbours), then
    concatenated. Ordinary communes go straight through. See _fetch_parcel_zoning_one."""
    return _per_code(_fetch_parcel_zoning_one, cfg, parcels)


def _fetch_parcel_zoning_one(cfg, parcels: pd.DataFrame) -> pd.DataFrame:
    """GPU (Géoportail de l'Urbanisme) zoning per parcel -> idpar, zone_typ.

    Classifies building-less parcels' legal constructibility. Spatial-joins each
    parcel to the PLU/PLUi `zone_urba` polygons (dominant overlap area) and
    returns its `typezone` (U / AUc / AUs / AU / A / N), the detailed
    `libelle`, and the zone's stated use: `libelong` (long label) and
    `destdomi` (CNIG "vocation dominante": 01 habitat, 02 activité, 03 mixte,
    04 loisirs et tourisme, 05 équipement, 07 agricole, 08 espace naturel…),
    which land_use.zone_use reads to tell a park or business zone from a
    housing zone inside type U. Parcels with no zoning coverage (RNU communes,
    slivers) come back with zone_typ=None so the caller can fall back.
    """
    import geopandas as gpd

    pg = parcels_to_gdf(parcels)[["idpar", "geometry"]]
    feats = _wfs_features(SRC["gpu_zone_urba_layer"], pg.total_bounds,
                          paginate=False)
    if not feats:
        print(f"  [{cfg.name}] no GPU zoning (likely RNU commune); fallback used")
        return pd.DataFrame({"idpar": pg["idpar"], "zone_typ": None,
                             "zone_libelle": None, "zone_libelong": None,
                             "zone_destdomi": None})

    keep = ["geometry", "typezone", "libelle", "libelong", "destdomi"]
    zg = gpd.GeoDataFrame.from_features(feats, crs=CRS_METRIC)
    zg = zg[[c for c in keep if c in zg.columns]].copy()

    inter = gpd.overlay(pg, zg, how="intersection", keep_geom_type=True)
    inter["ov_area"] = inter.geometry.area
    # dominant zone per parcel = largest overlap
    cols = [c for c in ("typezone", "libelle", "libelong", "destdomi") if c in inter.columns]
    dom = (inter.sort_values("ov_area")
                .groupby("idpar").tail(1)[["idpar", *cols]])
    out = pg[["idpar"]].merge(
        dom.rename(columns={"typezone": "zone_typ", "libelle": "zone_libelle",
                            "libelong": "zone_libelong", "destdomi": "zone_destdomi"}),
        on="idpar", how="left")
    for c in ("zone_libelong", "zone_destdomi"):     # older GPU layers lack them
        if c not in out.columns:
            out[c] = None
    cov = out["zone_typ"].notna().mean()
    print(f"  [{cfg.name}] GPU zoning: {cov:.0%} of parcels covered "
          f"({out['zone_typ'].value_counts().to_dict()})")
    return out


def fetch_land_use_shares(cfg, parcels: pd.DataFrame) -> pd.DataFrame:
    """BD TOPO land-use cover of each parcel (land_use.bdtopo_use_shares):
    the share of its area under public open space, cemeteries, sports grounds
    and water, and under business, transport and public-facility sites.

    Reads the BD TOPO V3 layers in land_use.BDTOPO_LAND_USE_LAYERS from the
    same Géoplateforme WFS as the buildings, one arrondissement bbox at a time
    for Paris and Lyon. Returns idpar, bdtopo_open_share,
    bdtopo_activity_share."""
    return _per_code(_fetch_land_use_shares_one, cfg, parcels)


def _fetch_land_use_shares_one(cfg, parcels: pd.DataFrame) -> pd.DataFrame:
    import geopandas as gpd
    import land_use

    pg = parcels_to_gdf(parcels)[["idpar", "geometry"]]
    rows = []
    for layer in land_use.BDTOPO_LAND_USE_LAYERS:
        for f in _wfs_features(layer, pg.total_bounds):
            use = land_use.bdtopo_feature_use(layer, f.get("properties") or {})
            if use is not None and f.get("geometry"):
                rows.append({"geometry": f["geometry"], "use": use, "layer": layer})
    if rows:
        fg = gpd.GeoDataFrame.from_features(
            [{"type": "Feature", "geometry": r["geometry"],
              "properties": {"use": r["use"], "layer": r["layer"]}} for r in rows],
            crs=CRS_METRIC)
    else:
        fg = gpd.GeoDataFrame({"use": [], "layer": []}, geometry=[], crs=CRS_METRIC)
    print(f"  [{cfg.name}] BD TOPO land use: "
          f"{fg['layer'].str.split(':').str[-1].value_counts().to_dict() if len(fg) else {}} features")
    return land_use.bdtopo_use_shares(pg, fg)


def tab_comparables(cfg, tab: pd.DataFrame,
                    deflator: dict | None = None) -> pd.DataFrame:
    """Clean terrain-à-bâtir €/m² comparables from DVF land sales.

    DVF `valeur_fonciere / surface_terrain` is contaminated for most cultures
    (mutations bundle buildings + several parcels), so we trust ONLY rows coded
    `terrains a bâtir`, aggregate to the mutation, trim outliers, and return one
    cleaned row per sale: idmut, eur_m2_land, lat, lon. The caller assigns grid
    cells and computes cell/commune medians with shrinkage.
    """
    t = tab[tab["nature_culture"].astype(str).str.contains("bâtir", na=False)].copy()
    if t.empty:
        return pd.DataFrame(columns=["eur_m2_land", "lat", "lon"])
    if deflator and "date_mutation" in t.columns:
        # building-plot prices follow the house market: deflate with the
        # area's house index (see estimate.deflator_factors)
        year = pd.to_datetime(t["date_mutation"], errors="coerce").dt.year
        nested = all(isinstance(v, dict) for v in deflator.values())
        f = year.map(deflator.get("Maison", {}) if nested else deflator).fillna(1.0)
        t["valeur_fonciere"] = pd.to_numeric(t["valeur_fonciere"], errors="coerce") * f
    g = (t.groupby("id_mutation")
          .agg(price=("valeur_fonciere", "first"),
               surface=("surface_terrain", "sum"),
               lat=("latitude", "mean"), lon=("longitude", "mean"))
          .reset_index())
    g = g[(g["surface"] > 0) & (g["price"] > 0)]
    g["eur_m2_land"] = g["price"] / g["surface"]
    lo, hi = g["eur_m2_land"].quantile([0.05, 0.95])
    g = g[(g["eur_m2_land"] >= lo) & (g["eur_m2_land"] <= hi)]
    print(f"  [{cfg.name}] {len(g)} clean terrain-à-bâtir comparables "
          f"(median €{g['eur_m2_land'].median():,.0f}/m²)")
    return g[["eur_m2_land", "lat", "lon"]]


# ------------------------------------------------------------------ #
# Linear-time tag scan ([^<>]* cannot run past the next tag), then one bounded
# attribute lookup per tag: a hostile body cannot trigger quadratic backtracking.
_SDMX_TAG = re.compile(r"<(Series|Obs)\b([^<>]*)>")
_SDMX_ATTR = {k: re.compile(rf'\b{k}="([^"<>]*)"') for k in
              ("IDBANK", "FREQ", "TIME_PERIOD", "OBS_VALUE")}
_MAX_SDMX_BYTES = 5_000_000


def _sdmx_attr(attrs: str, key: str):
    m = _SDMX_ATTR[key].search(attrs)
    return m.group(1) if m else None


def _parse_quarterly_sdmx(body: str, idbank: str) -> dict:
    """{year: {quarter: value}} from an INSEE BDM SDMX response for `idbank`.

    Strict: the response must describe exactly that quarterly series, every
    value must be a positive number, and no quarter may appear twice.
    """
    quarters, seen = {}, set()
    for tag, attrs in _SDMX_TAG.findall(body):
        if tag == "Series":
            seen.add((_sdmx_attr(attrs, "IDBANK"), _sdmx_attr(attrs, "FREQ")))
            continue
        tp, val = _sdmx_attr(attrs, "TIME_PERIOD"), _sdmx_attr(attrs, "OBS_VALUE")
        m = re.fullmatch(r"([0-9]{4})-Q([1-4])", tp or "")
        if not m or val is None:
            continue
        v = float(val)                       # garbage raises ValueError
        if not v > 0:
            raise ValueError(f"{idbank}: non-positive index value {val!r} at {tp}")
        y, q = int(m.group(1)), int(m.group(2))
        if q in quarters.setdefault(y, {}):
            raise ValueError(f"{idbank}: quarter {tp} appears twice")
        quarters[y][q] = v
    if seen != {(idbank, "T")}:
        raise ValueError(f"INSEE BDM response is not quarterly series {idbank}: {seen}")
    if not quarters:
        raise ValueError(f"INSEE BDM returned no observations for {idbank}")
    return quarters


def fetch_price_index_annual(idbank: str, start: int = 2019) -> dict:
    """Annual averages {year: value} of one quarterly INSEE BDM series.

    Only years with all four quarters are returned, so a partly published
    year can never pose as a full one. Raises on an error message, a wrong
    series or implausible values; a response that fails to parse is evicted
    from the download cache so the next run fetches it afresh.
    """
    if not re.fullmatch(r"[0-9]{9}", str(idbank)):
        raise ValueError(f"not an INSEE idbank: {idbank!r}")
    url = SRC["insee_bdm_series"].format(idbank=idbank, start=int(start))
    raw = _get(url)
    try:
        if len(raw) > _MAX_SDMX_BYTES:
            raise ValueError(f"INSEE BDM response for {idbank} is implausibly large")
        quarters = _parse_quarterly_sdmx(raw.decode("utf-8", errors="replace"), idbank)
    except ValueError:
        _evict_cache(url)
        raise
    return {y: sum(qs.values()) / 4.0 for y, qs in sorted(quarters.items())
            if len(qs) == 4}


def _evict_cache(url: str) -> None:
    """Drop a cached body that turned out to be unusable."""
    if CACHE_DIR:
        (Path(CACHE_DIR) / hashlib.sha256(url.encode()).hexdigest()).unlink(missing_ok=True)


# ------------------------------------------------------------------ #
def fetch_rei_tfpb_produit(cfg, layers=("Commune", "GFP"),
                           year: int | None = None) -> float:
    """REI foncier bâti (FB) 'montant réel' for the commune, via OFGL.

    Revenue-neutrality target = the FB produit actually levied. OFGL's
    Opendatasoft REI is long-format; we pull the FB 'MONTANT RÉEL' line for
    each beneficiary layer in `layers` and sum. Default layers = Commune +
    intercommunalité (GFP): the local foncier-bâti envelope being redistributed.

    POLICY CHOICE (one of LVTShift's 5 upfront questions): which layers'
    revenue is held neutral. Pass layers=("Commune",) for the commune share
    only, or add TSE/GEMAPI dispositifs if they are in scope.

    Uses the latest REI millésime available if `year` (default cfg.reference_year)
    has no data yet — OFGL typically lags the reference year by ~1.
    """
    where = f'idcom="{cfg.insee_code}" and dispositif_fiscal="FB" and varlib like "MONTANT"'
    rows, offset = [], 0
    while True:
        q = urllib.parse.urlencode({
            "where": where, "limit": 100, "offset": offset,
            "select": "annee,destinataire,varlib,valeur",
        })
        page = json.loads(_get(f"{SRC['ofgl_rei']}?{q}")).get("results", [])
        rows.extend(page)
        if len(page) < 100:
            break
        offset += 100

    # keep only the "MONTANT RÉEL" lines (exclude lissage / coeff-correcteur)
    real = [r for r in rows
            if r.get("valeur") is not None
            and "MONTANT R" in (r.get("varlib") or "").upper()
            and r.get("destinataire") in layers]
    if not real:
        raise RuntimeError(
            f"No FB 'MONTANT RÉEL' found for {cfg.name} ({cfg.insee_code}) "
            f"in layers {layers}; inspect OFGL REI for this commune.")

    years = sorted({r["annee"] for r in real})
    want = str(year or cfg.reference_year)
    use = want if want in years else years[-1]
    total = sum(r["valeur"] for r in real if r["annee"] == use)
    print(f"  [{cfg.name}] REI FB produit {use}: €{total:,.0f} "
          f"(layers {'+'.join(layers)})"
          + ("" if use == want else f"  [{want} unavailable, used {use}]"))
    return float(total)


def _ofgl_records(url: str, where: str, select: str, max_pages: int = 5) -> list:
    """All records of an OFGL Opendatasoft query (paged, cached via _get).
    A per-commune query returns a handful of rows; more than max_pages pages
    means the filter matched far more than one commune, so it fails."""
    rows, offset = [], 0
    while True:
        if offset >= 100 * max_pages:
            raise IngestUnavailable("REI", f"query returned over {offset} rows: {where[:80]}")
        q = urllib.parse.urlencode({"where": where, "select": select,
                                    "limit": 100, "offset": offset})
        page = json.loads(_get(f"{url}?{q}")).get("results", [])
        rows.extend(page)
        if len(page) < 100:
            return rows
        offset += 100


def fetch_rei_baseline_split(cfg) -> dict:
    """
    Shares of the commune's TFPB base held by industrial establishments and by
    professional premises, from open REI aggregates (config.BASELINE_MODEL;
    docs/research/tfpb-baseline-calibration.md).

    Returns {"industrial": float, "professional": float, "year": int,
    "pro_source": "T29_1" | "T29-X503"}; raises IngestUnavailable when the
    REI lines needed are missing (the caller then keeps the floor-area
    baseline and says so).
    """
    try:
        return _rei_baseline_split(cfg)
    except IngestUnavailable:
        raise
    except Exception as exc:     # any malformed answer: fall back, never crash
        raise IngestUnavailable("REI", f"baseline split for {cfg.insee_code}: "
                                       f"{type(exc).__name__}: {exc}") from exc


def _num(v):
    """A finite float, or None (missing, text, NaN, inf)."""
    import math
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    v = float(v)
    return v if math.isfinite(v) else None


def _rei_baseline_split(cfg) -> dict:
    from config import BASELINE_MODEL as M
    target_year = int(M["rei_year"])
    wanted = ("E11", "WC75", "T29", "T29_1", "X503")
    vars_sql = ",".join(f'"{v}"' for v in wanted)
    rei, year = {}, str(target_year)
    for yr in (target_year, target_year - 1):
        cand = {}
        for r in _ofgl_records(SRC["ofgl_rei"], f'idcom="{cfg.insee_code}" and annee="{yr}" '
                                                f'and var in ({vars_sql})', "var,valeur"):
            var = r.get("var")
            if var in cand:
                raise IngestUnavailable("REI", f"duplicate REI line {var} for {cfg.insee_code}")
            cand[var] = _num(r.get("valeur"))
        if cand.get("E11") and cand["E11"] > 0:
            rei, year = cand, str(yr)
            break
    e11 = rei.get("E11")
    if not e11 or e11 <= 0:
        raise IngestUnavailable("REI", f"no TFPB base (E11) {target_year} for {cfg.insee_code}")
    rates = {r.get("destinataire"): _num(r.get("taux_net")) for r in _ofgl_records(
        SRC["ofgl_base_fiscale"],
        f'idcom="{cfg.insee_code}" and exer="{M["rates_year"]}" and dispositif_fiscal="TFPB"',
        "destinataire,taux_net")}
    t_com = rates.get("Commune")
    if not t_com or t_com <= 0:
        raise IngestUnavailable("REI", f"no {M['rates_year']} TFPB rate for {cfg.insee_code}")
    # Métropole de Lyon communes: the law uses the Rhône 2014 rate, not the
    # Métropole's 2020 rate that the simplified base reports as 'Département';
    # Paris levies both shares under one commune rate (no département line)
    if cfg.departement == "69":
        t_dep = M["rhone_2014_fb_rate"]
    elif cfg.departement == "75":
        t_dep = 0.0
    else:
        t_dep = rates.get("Département")
        if t_dep is None or t_dep < 0:
            raise IngestUnavailable("REI", f"no {M['rates_year']} département TFPB rate "
                                           f"for {cfg.insee_code}")
    industrial = (rei.get("WC75") or 0.0) / ((t_com + t_dep) / 100.0)
    if rei.get("T29_1"):
        cfe_pro, src = rei["T29_1"], "T29_1"
    elif rei.get("T29") is not None:
        cfe_pro, src = max(rei["T29"] - (rei.get("X503") or 0.0), 0.0), "T29-X503"
    else:
        raise IngestUnavailable("REI", f"no CFE base (T29) {year} for {cfg.insee_code}")
    pro = M["pro_cfe_factor"] * cfe_pro * M["pro_undercount_scale"]
    pro_low = M["pro_cfe_factor"] * cfe_pro * M["pro_undercount_scale_low"]
    out = {"industrial": industrial / e11, "professional": pro / e11,
           "professional_low": pro_low / e11, "low_source": "cfe_raw",
           "year": int(year), "pro_source": src}
    # published alternative: the local share implied by the 2017 taxe
    # d'habitation; 2 × today's industrial share undoes the 2021 halving
    housing17 = (fetch_th2017_housing_share(cfg.insee_code)
                 if M.get("alt_source") == "th2017" else None)
    if housing17 is not None:
        out["professional_low"] = min(1.0, max(0.0, 1.0 - housing17 - 2.0 * out["industrial"]))
        out["low_source"] = "th2017"
        out["housing_share_2017"] = housing17
    if not all(0 <= out[k] <= 1 for k in ("industrial", "professional", "professional_low")):
        raise IngestUnavailable("REI", f"implausible baseline split for {cfg.insee_code}: {out}")
    print(f"  [{cfg.name}] TFPB base {year}: industrial {100 * out['industrial']:.1f}%, "
          f"professional {100 * out['professional']:.1f}% ({src}); alternative "
          f"{100 * out['professional_low']:.1f}% ({out['low_source']})")
    return out


# REI lines of the taxe foncière sur les propriétés non bâties (FNB) and of its
# additional tax (TAFNB, CGI art. 1519 I), by beneficiary layer: TFPNB net
# base and amount, TAFNB net bases and amounts (the Métropole du Grand Paris
# reports its own). The TAFNB is levied by the commune or by its EPCI.
_TFPNB_LINES = {
    "Commune": {"base": "B11", "amount": "B13", "tafnb_amount": ("B13TAFNB",)},
    "GFP": {"base": "B31", "amount": "B33", "tafnb_amount": ("B33TAFNB", "B33MGPTAFNB")},
}
_TAFNB_BASES = ("B11TAFNB", "B31TAFNB", "B31MGPTAFNB")


def fetch_rei_unbuilt_replaced(cfg, layers=("Commune", "GFP"),
                               year: int | None = None) -> dict:
    """
    The tax on non-agricultural unbuilt land that the reform replaces: the
    non-agricultural share of the commune's TFPNB, plus the TAFNB.

    No source publishes the TFPNB by kind of land. The TAFNB is assessed on
    cadastral groups 7 and 10–13 only (quarries, building plots, amenity land,
    railways, sols; BOI-IF-AUT-80), so TAFNB base ÷ TFPNB base is the
    non-agricultural share of the base, and of the amount since one rate
    applies to every group (docs/research/tfpnb_farm_split.py, which rebuilds
    the national split the same way). Agricultural and natural land keeps its
    TFPNB, outside the reform.

    Returns {"amount": €, "tfpnb": €, "tafnb": €, "non_agricultural_share":
    float, "year": int} over the beneficiary `layers` held revenue-neutral.
    Raises IngestUnavailable when the commune has no TFPNB line for the year
    (the caller then replaces nothing and says so).
    """
    target_year = int(year or cfg.reference_year)
    wanted = sorted({v for spec in _TFPNB_LINES.values()
                     for v in (spec["base"], spec["amount"], *spec["tafnb_amount"])}
                    | set(_TAFNB_BASES))
    vars_sql = ",".join(f'"{v}"' for v in wanted)
    rei, year = {}, target_year
    for yr in (target_year, target_year - 1):
        try:
            rows = _ofgl_records(SRC["ofgl_rei"], f'idcom="{cfg.insee_code}" and annee="{yr}" '
                                                  f'and var in ({vars_sql})', "var,valeur")
        except IngestUnavailable:
            raise
        except Exception as exc:     # any malformed answer: replace nothing, never crash
            raise IngestUnavailable("REI", f"TFPNB for {cfg.insee_code}: "
                                           f"{type(exc).__name__}: {exc}") from exc
        if not isinstance(rows, list):
            raise IngestUnavailable("REI", f"TFPNB for {cfg.insee_code}: malformed answer")
        cand = {}
        for r in rows:
            var = r.get("var") if isinstance(r, dict) else None
            if not isinstance(var, str) or var not in wanted:
                raise IngestUnavailable("REI", f"unexpected REI row for {cfg.insee_code}")
            if var in cand:
                raise IngestUnavailable("REI", f"duplicate REI line {var} for {cfg.insee_code}")
            raw = r.get("valeur")
            val = _num(raw)
            # a missing value is an absent line; text, NaN or infinity is a bad
            # answer, never silently read as zero
            if raw is not None and val is None:
                raise IngestUnavailable("REI", f"non-numeric REI line {var} for {cfg.insee_code}")
            if val is not None and val < 0:
                raise IngestUnavailable("REI", f"negative REI line {var} for {cfg.insee_code}")
            cand[var] = val or 0.0
        if any(cand.get(_TFPNB_LINES[k]["base"]) for k in _TFPNB_LINES):
            rei, year = cand, yr
            break
    if not any(rei.get(_TFPNB_LINES[k]["base"]) for k in _TFPNB_LINES):
        raise IngestUnavailable("REI", f"no TFPNB base {target_year} for {cfg.insee_code}")
    tafnb_base = sum(rei.get(v, 0.0) for v in _TAFNB_BASES)
    # The art. 1396 surcharge on building land raises the commune's base but
    # neither the EPCI's nor the TAFNB's, so it would be counted as farmland.
    # No modelled commune showed it in 2025 (docs/research/tfpnb-2026-11/).
    b_com, b_gfp = rei.get("B11", 0.0), rei.get("B31", 0.0)
    if b_gfp > 0 and b_com > 1.01 * b_gfp:
        print(f"  [warn] [{cfg.name}] commune TFPNB base exceeds the EPCI's by "
              f"{100 * (b_com / b_gfp - 1):.0f}%: a building-land surcharge (CGI 1396) "
              f"may be undercounted in the amount replaced")
    tfpnb = tafnb = total = 0.0
    for layer in layers:
        spec = _TFPNB_LINES.get(layer)
        if spec is None:          # a layer with no unbuilt-land tax line (syndicates…)
            continue
        base, amount = rei.get(spec["base"], 0.0), rei.get(spec["amount"], 0.0)
        share = min(1.0, tafnb_base / base) if base > 0 else 0.0
        tfpnb += share * amount
        total += amount
        tafnb += sum(rei.get(v, 0.0) for v in spec["tafnb_amount"])
    out = {"amount": tfpnb + tafnb, "tfpnb": tfpnb, "tafnb": tafnb,
           "non_agricultural_share": (tfpnb / total) if total > 0 else 0.0,
           "year": year}
    print(f"  [{cfg.name}] unbuilt-land tax replaced {year}: €{out['amount']:,.0f} "
          f"(TFPNB €{tfpnb:,.0f}, {100 * out['non_agricultural_share']:.0f}% of the "
          f"commune's; TAFNB €{tafnb:,.0f})")
    return out


_TH2017: dict | None = None


def fetch_th2017_housing_share(insee: str) -> float | None:
    """Housing share of a commune's TFPB base implied by the 2017 taxe
    d'habitation, 0.5 × J11 / E11 (REI 2017; tfpb-baseline-calibration.md §9.5).

    The REI 2017 zip (≈ 94 MB) is read once per process, from LVTFR_REI2017_ZIP
    (a local copy) or the DGFiP attachment through the download cache. None
    when the file cannot be read, the commune has no 2017 line (a later
    merger, say) or its share falls outside (0, 1) (Sathonay-Camp: 1.11): the
    caller then keeps the raw CFE alternative.
    """
    global _TH2017
    if _TH2017 is None:
        try:
            _TH2017 = _read_th2017()
        except Exception as exc:          # never let the alternative break a run
            print(f"  [REI 2017] unavailable ({type(exc).__name__}: {exc}); "
                  f"raw CFE alternative kept")
            _TH2017 = {}
    v = _TH2017.get(str(insee))
    return v if v is not None and 0.0 < v < 1.0 else None


def _read_th2017() -> dict:
    member = "REI-2017-fichier-notice-trace/REI_COMPLET_2017.xlsx"
    local = os.environ.get("LVTFR_REI2017_ZIP")
    raw = Path(local).read_bytes() if local else _get(SRC["rei_2017_zip"], timeout=600)
    xlsx = zipfile.ZipFile(io.BytesIO(raw)).read(member)
    try:
        from python_calamine import CalamineWorkbook
        rows = CalamineWorkbook.from_filelike(io.BytesIO(xlsx)).get_sheet_by_index(0).to_python()
        hdr, body = [str(h) for h in rows[0]], rows[1:]
    except ImportError:                    # openpyxl: several minutes, once
        import openpyxl
        ws = openpyxl.load_workbook(io.BytesIO(xlsx), read_only=True).worksheets[0]
        it = ws.iter_rows(values_only=True)
        hdr, body = [str(h) for h in next(it)], it
    i_dep, i_com, i_e11, i_j11 = (hdr.index(c) for c in ("DEP", "COM", "E11", "J11"))
    out = {}
    for r in body:
        e11, j11 = _num(_to_float(r[i_e11])), _num(_to_float(r[i_j11]))
        if not e11 or e11 <= 0 or j11 is None:
            continue
        dep = str(r[i_dep]).split(".")[0]
        com = str(r[i_com]).split(".")[0].zfill(3)
        # overseas départements carry three digits (971 + 01 = 97101)
        code = dep + com[-2:] if dep.startswith("97") and len(dep) == 3 else dep.zfill(2)[:2] + com
        out[code] = 0.5 * j11 / e11
    if len(out) < 30_000:                 # a truncated or wrong file
        raise ValueError(f"only {len(out)} communes read")
    return out


def _to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ #
def fetch_parcel_iris(cfg, parcels: pd.DataFrame) -> pd.DataFrame:
    """Per-data-code wrapper: Paris/Lyon are fetched one arrondissement bbox
    at a time (a whole-city bbox is huge and drags in the neighbours), then
    concatenated. Ordinary communes go straight through. See _fetch_parcel_iris_one."""
    return _per_code(_fetch_parcel_iris_one, cfg, parcels)


def _fetch_parcel_iris_one(cfg, parcels: pd.DataFrame) -> pd.DataFrame:
    """IRIS code per parcel -> idpar, iris (9-digit code_iris).

    Spatial-joins each parcel to the IGN IRIS contours (dominant overlap area),
    giving the join key for Filosofi income. IRIS tile the whole commune, so
    every parcel gets one. Same WFS/overlay pattern as fetch_parcel_zoning.
    """
    import geopandas as gpd

    pg = parcels_to_gdf(parcels)[["idpar", "geometry"]]
    feats = _wfs_features(SRC["iris_contours_layer"], pg.total_bounds)
    if not feats:
        return pd.DataFrame({"idpar": pg["idpar"], "iris": None})

    ig = gpd.GeoDataFrame.from_features(feats, crs=CRS_METRIC)[["geometry", "code_iris"]]
    inter = gpd.overlay(pg, ig, how="intersection", keep_geom_type=True)
    inter["ov_area"] = inter.geometry.area
    dom = (inter.sort_values("ov_area").groupby("idpar").tail(1)[["idpar", "code_iris"]])
    out = pg[["idpar"]].merge(dom, on="idpar", how="left").rename(
        columns={"code_iris": "iris"})
    print(f"  [{cfg.name}] IRIS join: {out['iris'].nunique()} IRIS, "
          f"{out['iris'].notna().mean():.0%} of parcels matched")
    return out


_FILOSOFI = None


def _filosofi_table() -> pd.DataFrame:
    """The national Filosofi IRIS table, downloaded once per process."""
    global _FILOSOFI
    if _FILOSOFI is None:
        raw = _get(SRC["filosofi_iris_csv"])
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            name = next(n for n in z.namelist()
                        if n.upper().endswith(".CSV") and not n.lower().startswith("meta"))
            with z.open(name) as fh:
                _FILOSOFI = pd.read_csv(fh, sep=";", dtype={"IRIS": str})
    return _FILOSOFI


def fetch_filosofi_iris(cfg) -> pd.DataFrame:
    """INSEE Filosofi (2021) median disposable income per IRIS -> iris,
    median_income_eur.

    Vintage: 2021. INSEE published a « Filosofi 2 » 2023 vintage with
    IRIS-level indicators in May 2026 (methodological break, not directly
    comparable); 2021 is retained pending evaluation — see METHODOLOGY §6.
    The CSV is keyed on the 9-digit IRIS code; median disposable income per
    consumption unit is DISP_MED21. We keep this commune's IRIS (code starts
    with cfg.insee_code).

    Caveat: Filosofi IRIS exists only for communes >= 5 000 inhabitants, and some
    IRIS are statistically suppressed (blank) — those come back NaN and simply
    drop out of the income quintiles. Income drives only the distributional
    charts; run_pipeline.run still works with iris_income=None.
    """
    df = _filosofi_table().copy()

    # IRIS codes are prefixed by the data code (arrondissement for Paris/Lyon)
    df = df[df["IRIS"].str.startswith(tuple(data_codes_of(cfg)))].copy()
    df["median_income_eur"] = pd.to_numeric(df["DISP_MED21"], errors="coerce")
    out = (df[["IRIS", "median_income_eur"]]
           .rename(columns={"IRIS": "iris"})
           .dropna(subset=["median_income_eur"]))
    print(f"  [{cfg.name}] Filosofi: {len(out)} IRIS with income "
          f"(median €{out['median_income_eur'].median():,.0f})")
    return out
