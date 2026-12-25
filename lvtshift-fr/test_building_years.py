"""Construction years of housing from the tax files (BDNB)."""
import http.client
import http.server
import io
import json
import threading
import types
import urllib.error
import zipfile
import zlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import export_web as ew
import ingest
import run_commune
import run_pipeline as rp

CFG = types.SimpleNamespace(name="Test", insee_code="29075", departement="29")


def _groups(*rows):
    return pd.DataFrame(rows, columns=["parcelle_id", "annee_construction",
                                       "usage_niveau_1_txt", "nb_log"])


def _years(groups):
    return ingest.tax_file_year_per_parcel(groups).set_index("idpar")["year_built_tax"]


def test_parcel_takes_the_dwelling_weighted_median_year():
    y = _years(_groups(("A", 1950, "Résidentiel individuel", 1),
                       ("A", 2010, "Résidentiel collectif", 30),
                       ("A", 1900, "Résidentiel individuel", 1),
                       ("A", 2020, "Résidentiel individuel", 1),
                       ("B", 1972, "Résidentiel individuel", 1)))
    assert y.to_dict() == {"A": 2010, "B": 1972}


def test_only_plausible_years_of_housing_count():
    y = _years(_groups(("shop", 1990, "Tertiaire & Autres", 0),
                       ("mixed", 1965, "Tertiaire & Autres", 4),
                       ("typo", 19, "Résidentiel individuel", 1),
                       ("none", np.nan, "Résidentiel individuel", 1),
                       ("nocount", 1930, "Résidentiel individuel", np.nan)))
    assert y.to_dict() == {"mixed": 1965, "nocount": 1930}


def _archive(member_prefix="csv/", year_col="annee_construction"):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("csv/other.csv", "x" * 50_000)
        z.writestr(member_prefix + "batiment_groupe_ffo_bat.csv",
                   f"batiment_groupe_id;{year_col};usage_niveau_1_txt;nb_log\n"
                   "g1;1983;Résidentiel individuel;1\ng2;1955;Résidentiel individuel;1\n")
        z.writestr(member_prefix + "rel_batiment_groupe_parcelle.csv",
                   "batiment_groupe_id;parcelle_id\ng1;29075000AA0001\n"
                   "g1;29075000AA0002\ng2;29019000AA0001\n")
    return b.getvalue()


def _serve(monkeypatch, body, status=206):
    seen = []

    def download(url, timeout=180, retries=5, headers=None, method="GET",
                 max_bytes=None):
        seen.append(url)
        if method == "HEAD":
            return b"", 200, {"Content-Length": str(len(body))}
        a, b = headers["Range"].removeprefix("bytes=").split("-")
        assert max_bytes == int(b) - int(a) + 1      # never the whole archive
        return (body[int(a):int(b) + 1] if status == 206 else body), status, {}
    monkeypatch.setattr(ingest, "_download", download)
    return seen


def test_fetch_reads_two_tables_of_the_department_archive(monkeypatch, tmp_path):
    seen = _serve(monkeypatch, _archive())
    monkeypatch.setattr(ingest, "CACHE_DIR", str(tmp_path))
    parcels = pd.DataFrame({"idpar": ["29075000AA0001", "29075000AA0002", "29075000AA0003"]})
    out = ingest.fetch_tax_file_year(CFG, parcels)
    # a group spanning two parcels dates both; the neighbouring commune is left out
    assert out.set_index("idpar")["year_built_tax"].to_dict() == {
        "29075000AA0001": 1983, "29075000AA0002": 1983}
    assert all("dep29" in u for u in seen)
    # the second run reads the two cached tables only
    seen.clear()
    ingest.fetch_tax_file_year(CFG, parcels)
    assert not seen and len(list(tmp_path.iterdir())) == 2


def test_a_server_that_ignores_ranges_is_refused(monkeypatch):
    _serve(monkeypatch, b"0123456789", status=200)
    f = ingest._RemoteFile("https://example.org/x.zip")
    f.seek(-4, io.SEEK_END)
    with pytest.raises(RuntimeError, match="range request"):
        f.read(2)
    _serve(monkeypatch, b"0123456789")
    f = ingest._RemoteFile("https://example.org/x.zip")
    f.seek(-4, io.SEEK_END)
    assert f.read(2) == b"67" and f.read(9) == b"89" and f.read(1) == b""


def test_a_garbled_http_answer_stops_the_run(monkeypatch):
    def garbled(*a, **k):
        raise http.client.BadStatusLine("?")
    monkeypatch.setattr(ingest, "_download", garbled)
    monkeypatch.setattr(ingest, "CACHE_DIR", None)
    with pytest.raises(ingest.IngestUnavailable):
        ingest.fetch_tax_file_year(CFG, pd.DataFrame({"idpar": ["29075000AA0001"]}))


@pytest.mark.parametrize("body, status", [
    (_archive(), 200),                      # the server ignores the range
    (_archive("other/"), 206),              # a table has moved
    (_archive(year_col="annee"), 206),      # a column was renamed
    (b"<html>maintenance</html>", 206)])    # not an archive
def test_unreadable_archive_stops_the_run(monkeypatch, body, status):
    _serve(monkeypatch, body, status)
    monkeypatch.setattr(ingest, "CACHE_DIR", None)
    with pytest.raises(ingest.IngestUnavailable):
        ingest.fetch_tax_file_year(CFG, pd.DataFrame({"idpar": ["29075000AA0001"]}))


def test_damaged_or_oversized_tables_stop_the_run(monkeypatch):
    monkeypatch.setattr(ingest, "CACHE_DIR", None)
    parcels = pd.DataFrame({"idpar": ["29075000AA0001"]})

    def fails(match):
        with pytest.raises(ingest.IngestUnavailable, match=match):
            ingest.fetch_tax_file_year(CFG, parcels)
    # compressed data that no longer decompresses: zlib.error, not BadZipFile
    body = bytearray(_archive())
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        i = z.getinfo("csv/batiment_groupe_ffo_bat.csv")
    start = i.header_offset + 30 + len(i.filename)
    body[start:start + i.compress_size] = b"\xff" * i.compress_size
    with pytest.raises(zlib.error), zipfile.ZipFile(io.BytesIO(body)) as z:
        z.read(i.filename)
    _serve(monkeypatch, bytes(body))
    fails("department 29")
    # no file size announced
    monkeypatch.setattr(ingest, "_download", lambda *a, **k: (b"", 200, {}))
    fails("no file size")
    # a table far larger than any real one
    _serve(monkeypatch, _archive())
    monkeypatch.setattr(ingest, "_MAX_MEMBER_BYTES", 50)
    fails("unexpectedly large")


def test_limited_download_stops_early_and_retries_a_cut_transfer(monkeypatch):
    sent = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            sent.append(self.path)
            self.send_response(200)
            self.send_header("Content-Length", "10")
            self.end_headers()
            cut = self.path == "/cut" and sent.count("/cut") == 1
            self.wfile.write(b"0123" if cut else b"0123456789")

        def log_message(self, *a):
            pass
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(ingest.time, "sleep", lambda s: None)
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        assert ingest._download(base + "/long", max_bytes=3)[0] == b"0123"
        assert ingest._download(base + "/cut", max_bytes=10)[0] == b"0123456789"
        assert sent.count("/cut") == 2
    finally:
        server.shutdown()
        server.server_close()


def test_commune_without_any_match_stops_the_run(monkeypatch):
    _serve(monkeypatch, _archive())
    monkeypatch.setattr(ingest, "CACHE_DIR", None)
    with pytest.raises(ingest.IngestUnavailable, match="no dated housing"):
        ingest.fetch_tax_file_year(CFG, pd.DataFrame({"idpar": ["75101000AA0001"]}))


def test_download_does_not_retry_a_missing_file(monkeypatch):
    calls = []

    def missing(req, timeout):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 404, "missing", {}, None)
    monkeypatch.setattr(ingest.urllib.request, "urlopen", missing)
    with pytest.raises(urllib.error.HTTPError):
        ingest._download("https://example.org/x")
    assert len(calls) == 1


def test_only_housing_with_a_tax_year_is_redated():
    b = pd.DataFrame({"idpar": ["A", "B", "A"], "footprint_m2": [100.0, 300.0, 500.0],
                      "usage": ["Résidentiel", "Résidentiel", "Industriel"],
                      "nature": [None, None, None], "construction_legere": [False] * 3,
                      "year_built": [1985.0, 1985.0, np.nan]})
    tax = pd.DataFrame({"idpar": ["A"], "year_built_tax": [1932.0]})
    out, dated = run_commune.date_housing(b, tax)
    assert out["year_built"].tolist()[:2] == [1932.0, 1985.0]
    assert np.isnan(out["year_built"].iloc[2])       # the workshop stays at mid-life
    assert dated == pytest.approx(0.25)
    assert b["year_built"].iloc[0] == 1985.0         # the input is not modified


@pytest.mark.parametrize("use_tax_year, years, source", [
    (True, [1932.0, 2005.0, 1985.0], "tax_files"),
    (False, [1980.0, 2005.0, 1985.0], "certificates")])
def test_the_run_applies_the_tax_years_over_the_certificates(monkeypatch, use_tax_year,
                                                             years, source):
    ids = ["A", "B", "C"]
    b = pd.DataFrame({"idpar": ids, "footprint_m2": [100.0] * 3, "n_levels": [1] * 3,
                      "n_dwellings": [1] * 3, "usage": ["Résidentiel"] * 3, "nature": [None] * 3,
                      "construction_legere": [False] * 3, "year_built": [np.nan, 2005.0, np.nan]})
    square = {"type": "Polygon", "coordinates": [
        [[-4.4, 48.4], [-4.399, 48.4], [-4.399, 48.401], [-4.4, 48.4]]]}
    parcels = pd.DataFrame({"idpar": ids, "parcel_area_m2": [500.0] * 3, "geometry": [square] * 3})
    sales = pd.DataFrame({"lat": [48.4], "lon": [-4.4]})
    for name, answer in {
            "fetch_parcels": parcels, "fetch_dvf": (sales, None), "fetch_buildings": b,
            "fetch_rei_tfpb_produit": 1.0, "fetch_filosofi_iris": None,
            "fetch_parcel_zoning": pd.DataFrame({"idpar": ids, "zone_typ": ["U"] * 3}),
            "fetch_parcel_iris": pd.DataFrame({"idpar": ids, "iris": ["1"] * 3}),
            "tab_comparables": pd.DataFrame({"eur_m2_land": []})}.items():
        monkeypatch.setattr(ingest, name, lambda *a, _r=answer, **k: _r)
    monkeypatch.setattr(ingest, "fetch_dpe_parcel_year", lambda cfg, p: (
        pd.DataFrame({"idpar": ["A"], "year_built_dpe": [1980.0]}), 1985.0))
    monkeypatch.setattr(ingest, "fetch_tax_file_year", lambda cfg, p: pd.DataFrame(
        {"idpar": ["A"], "year_built_tax": [1932.0]}))
    cfg = types.SimpleNamespace(**vars(CFG), activity_land_ratio=0.45)
    p, out, *_ = run_commune.prepare(
        cfg, (), use_exemptions=False, use_social=False, use_bdtopo_land_use=False,
        use_tax_year=use_tax_year)
    assert out["year_built"].tolist() == years and p.attrs["building_years"] == source


def test_every_published_territory_says_where_its_years_come_from():
    data = Path(__file__).parent / "site" / "public" / "data"
    keys = [c["commune_key"] for c in json.loads(
        (data / "index.json").read_text("utf-8"))["communes"]]
    assert len(keys) == 23
    for k in keys:
        d = json.loads((data / f"{k}.json").read_text("utf-8"))
        assert d["provenance"]["building_years"] == "tax_files", k


def _meta(folder, slug, **rec):
    (folder / f"{slug}.households.meta.json").write_text(json.dumps(rec), encoding="utf-8")


def test_the_payload_says_where_the_years_come_from(tmp_path):
    out = str(tmp_path)
    _meta(tmp_path, "cahors", building_years="tax_files")
    _meta(tmp_path, "figeac")                        # a run from before the field
    assert ew.load_building_years("cahors", out) == "tax_files"
    assert ew.load_building_years("figeac", out) == "certificates"
    assert ew._territory_building_years(["cahors"], out) == "tax_files"
    assert ew._territory_building_years(["cahors", "figeac"], out) == "mixed"
    _meta(tmp_path, "figeac", building_years="guess")
    with pytest.raises(ValueError, match="building_years"):
        ew.load_building_years("figeac", out)


@pytest.mark.parametrize("given, recorded", [
    ({}, "certificates"), ({"building_years": "tax_files"}, "tax_files")])
def test_the_run_records_where_the_years_come_from(tmp_path, given, recorded):
    from test_farmland import _world
    rp.run(*_world(), 2_000_000.0, out_dir=str(tmp_path), make_report=False, **given)
    meta = tmp_path / f"{rp.slug_of(rp.CFG)}.households.meta.json"
    assert json.loads(meta.read_text("utf-8"))["building_years"] == recorded
