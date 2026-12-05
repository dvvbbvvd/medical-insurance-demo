from pathlib import Path

import pytest

from medical_insurance.regions import RegionCatalog

REGIONS = Path("data/catalog/regions.json")


def test_guangdong_search_includes_guangzhou_but_not_zhejiang() -> None:
    catalog = RegionCatalog.from_file(REGIONS)
    assert catalog.search_codes("440000") == frozenset({"440000", "440100"})
    assert "330100" not in catalog.search_codes("440000")


def test_city_search_includes_its_province() -> None:
    catalog = RegionCatalog.from_file(REGIONS)
    assert catalog.search_codes("440100") == frozenset({"440100", "440000"})


def test_settlement_scope_uses_city_province_relationship() -> None:
    catalog = RegionCatalog.from_file(REGIONS)
    assert catalog.settlement_scope("440100", "440100").value == "within_province"
    assert catalog.settlement_scope("440100", "320100").value == "cross_province"
    assert catalog.settlement_scope("110000", "110000").value == "within_province"


def test_unknown_region_is_rejected() -> None:
    catalog = RegionCatalog.from_file(REGIONS)
    with pytest.raises(KeyError, match="999999"):
        catalog.get("999999")
