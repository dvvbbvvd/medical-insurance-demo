import json
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from medical_insurance.hospitals import HospitalCatalog

CITIES = (
    "110000",
    "120000",
    "310000",
    "500000",
    "440100",
    "320100",
    "230100",
    "610100",
    "330100",
)
REVIEW_CITIES = {"110000", "330100"}
HOSPITAL_DATA = Path("data/hospitals")
REVIEW_SOURCES = Path("data/catalog/review_sources.json")


@pytest.fixture(scope="module")
def catalog() -> HospitalCatalog:
    return HospitalCatalog.from_directory(HOSPITAL_DATA, REVIEW_SOURCES)


def test_every_curated_city_has_at_least_two_hospitals(
    catalog: HospitalCatalog,
) -> None:
    counts = Counter(hospital.city_code for hospital in catalog.all())

    assert set(counts) == set(CITIES)
    assert all(counts[city_code] >= 2 for city_code in CITIES)


@pytest.mark.parametrize("city_code", CITIES)
def test_each_hospital_has_current_official_grade_and_doctor_evidence(
    catalog: HospitalCatalog,
    city_code: str,
) -> None:
    hospitals = catalog.for_city(city_code)

    for hospital in hospitals:
        assert hospital.checked_at <= date(2026, 12, 5)
        assert date(2026, 12, 5) <= hospital.next_review_at
        assert hospital.grade_sources
        assert all(
            source.url.startswith("https://")
            for source in hospital.grade_sources
        )
        assert any(
            doctor.department_code == "cardiology"
            and doctor.official_profile_url.startswith("https://")
            for doctor in hospital.doctors
        )


def test_beijing_and_hangzhou_include_eligible_review_evidence(
    catalog: HospitalCatalog,
) -> None:
    config = json.loads(REVIEW_SOURCES.read_text(encoding="utf-8"))
    minimum = config["minimum_review_count"]

    for city_code in REVIEW_CITIES:
        eligible = [
            review
            for hospital in catalog.for_city(city_code)
            for review in hospital.reviews
            if review.platform in config["allowed_platforms"]
            and review.review_count >= minimum
            and review.collected_at <= date(2026, 12, 5)
        ]
        assert eligible, f"{city_code} 缺少可核验的评价汇总"


def test_coverage_marks_only_curated_cities_as_recommendable(
    catalog: HospitalCatalog,
) -> None:
    payload = json.loads(
        Path("data/catalog/coverage.json").read_text(encoding="utf-8")
    )
    statuses = {
        region["region_code"]: region["hospital_status"]
        for region in payload["regions"]
    }
    curated = {hospital.city_code for hospital in catalog.all()}

    assert all(statuses[city_code] == "recommendable" for city_code in curated)
    assert all(
        statuses[city_code] != "recommendable"
        for city_code in CITIES
        if city_code not in curated
    )


def test_product_hospital_data_is_not_fictional(
    catalog: HospitalCatalog,
) -> None:
    text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in HOSPITAL_DATA.glob("*.json")
    )

    assert "虚构医院" not in text
    assert "example.invalid" not in text
    assert "模拟患者评价" not in text
    for hospital in catalog.all():
        assert all(
            "example.com" not in source.url
            for source in hospital.grade_sources
        )
        assert all(
            "example.com" not in doctor.official_profile_url
            for doctor in hospital.doctors
        )


def test_source_audit_names_every_hospital(
    catalog: HospitalCatalog,
) -> None:
    audit = (HOSPITAL_DATA / "source-audit.md").read_text(encoding="utf-8")

    for hospital in catalog.all():
        assert hospital.name in audit
        assert hospital.grade_sources[0].url in audit
        assert "核验人" in audit
        assert "下次复核日期" in audit
