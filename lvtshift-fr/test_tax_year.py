"""The published year is the REI year the run used, not the configured one."""

import json

import pytest

import export_web as ew
from config import COMMUNES


def _side(tmp_path, key, rec):
    slug = ew._slug(COMMUNES[key])
    (tmp_path / f"{slug}.baseline.json").write_text(json.dumps(rec), encoding="utf-8")


def test_fallback_year_is_reported(tmp_path):
    _side(tmp_path, "marboz", {"targets": {"year": 2024}, "unbuilt": {"year": 2024}})
    assert ew.load_tax_year("marboz", str(tmp_path)) == 2024


def test_configured_year_without_a_record(tmp_path):
    ref = COMMUNES["marboz"].reference_year
    assert ew.load_tax_year("marboz", str(tmp_path)) == ref
    _side(tmp_path, "marboz", {"method": "floor_area", "targets": None})
    assert ew.load_tax_year("marboz", str(tmp_path)) == ref


def test_one_recorded_year_is_enough(tmp_path):
    _side(tmp_path, "marboz", {"targets": None, "unbuilt": {"year": 2024}})
    assert ew.load_tax_year("marboz", str(tmp_path)) == 2024


def test_conflicting_years_give_none(tmp_path):
    _side(tmp_path, "marboz", {"targets": {"year": 2024}, "unbuilt": {"year": 2025}})
    assert ew.load_tax_year("marboz", str(tmp_path)) is None


@pytest.mark.parametrize("bad", ["2024", True, 24, 2024.5])
def test_malformed_year_is_refused(tmp_path, bad):
    _side(tmp_path, "marboz", {"targets": {"year": bad}})
    with pytest.raises(ValueError):
        ew.load_tax_year("marboz", str(tmp_path))


def test_territory_year_needs_agreement(tmp_path):
    _side(tmp_path, "marboz", {"targets": {"year": 2024}})
    _side(tmp_path, "gimont", {"targets": {"year": 2025}})
    assert ew._territory_tax_year(["marboz", "gimont"], str(tmp_path)) is None
    assert ew._territory_tax_year(["marboz"], str(tmp_path)) == 2024
