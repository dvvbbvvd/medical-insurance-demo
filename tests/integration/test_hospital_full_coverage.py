from datetime import date, timedelta
from pathlib import Path

import pytest

from medical_insurance.emergency import EmergencyDetector
from medical_insurance.hospitals import HospitalCatalog
from medical_insurance.recommendation import (
    DepartmentMapper,
    HospitalRecommender,
    RecommendationConfig,
    RecommendationRequest,
)

HOSPITALS = Path("data/hospitals")
MAP = Path("data/catalog/symptom_department_map.json")
EMERGENCY = Path("data/catalog/emergency_terms.json")
WEIGHTS = Path("data/catalog/recommendation_weights.json")
REVIEWS = Path("data/catalog/review_sources.json")
SOURCE_AUDIT = HOSPITALS / "source-audit.md"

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
DIRECT_DEPARTMENTS = (
    "cardiology",
    "respiratory",
    "neurology",
    "gastroenterology",
    "pediatrics",
    "orthopedics",
    "dermatology",
    "ophthalmology",
    "otolaryngology",
)
FALLBACK_DEPARTMENTS = (
    "obstetrics_gynecology",
    "psychiatry",
    "general_internal_medicine",
)
DEPARTMENT_LABELS = {
    "cardiology": "心血管内科",
    "respiratory": "呼吸内科",
    "neurology": "神经内科",
    "gastroenterology": "消化内科",
    "pediatrics": "儿科",
    "orthopedics": "骨科",
    "dermatology": "皮肤科",
    "ophthalmology": "眼科",
    "otolaryngology": "耳鼻咽喉科",
    "obstetrics_gynecology": "妇产科",
    "psychiatry": "精神心理科",
    "general_internal_medicine": "普通内科",
}
AS_OF = date(2026, 12, 5)
CITY_CASES = (
    ("110000", "北京市"),
    ("120000", "天津市"),
    ("310000", "上海市"),
    ("500000", "重庆市"),
    ("440100", "广州市"),
    ("320100", "南京市"),
    ("230100", "哈尔滨市"),
    ("610100", "西安市"),
    ("330100", "杭州市"),
)


@pytest.fixture(scope="module")
def catalog() -> HospitalCatalog:
    return HospitalCatalog.from_directory(HOSPITALS, REVIEWS)


@pytest.fixture(scope="module")
def recommender(catalog: HospitalCatalog) -> HospitalRecommender:
    return HospitalRecommender(
        catalog=catalog,
        mapper=DepartmentMapper.from_file(MAP),
        emergency_detector=EmergencyDetector.from_file(EMERGENCY),
        config=RecommendationConfig.from_file(WEIGHTS),
    )


@pytest.mark.parametrize(("city_code", "city_name"), CITY_CASES)
def test_city_returns_same_city_hospital_for_all_12_departments(
    recommender: HospitalRecommender,
    city_code: str,
    city_name: str,
) -> None:
    for department_code in DIRECT_DEPARTMENTS:
        response = recommender.recommend(
            RecommendationRequest(
                city_code=city_code,
                description=f"{city_name}{DEPARTMENT_LABELS[department_code]}咨询",
                department_code=department_code,
                as_of=AS_OF,
            )
        )

        assert response.status == "ranked"
        assert response.hospitals
        assert {
            hospital.hospital.city_code for hospital in response.hospitals
        } == {city_code}

    for department_code in FALLBACK_DEPARTMENTS:
        response = recommender.recommend(
            RecommendationRequest(
                city_code=city_code,
                description=f"{city_name}{DEPARTMENT_LABELS[department_code]}咨询",
                department_code=department_code,
                as_of=AS_OF,
            )
        )

        assert response.status == "same_city_fallback"
        assert response.fallback_hospitals
        assert {
            hospital.city_code for hospital in response.fallback_hospitals
        } == {city_code}


@pytest.mark.parametrize(("city_code", "_city_name"), CITY_CASES)
def test_city_has_nine_direct_departments(
    recommender: HospitalRecommender,
    city_code: str,
    _city_name: str,
) -> None:
    assert recommender.direct_department_coverage(
        city_code,
        [*DIRECT_DEPARTMENTS, *FALLBACK_DEPARTMENTS],
        AS_OF,
    ) == (9, 12)


def test_every_current_doctor_has_complete_source_audit(
    catalog: HospitalCatalog,
) -> None:
    audit_lines = SOURCE_AUDIT.read_text(encoding="utf-8").splitlines()

    for hospital in catalog.all():
        for doctor in hospital.doctors:
            latest_review = doctor.source_checked_at + timedelta(days=365)
            matching_lines = [
                line
                for line in audit_lines
                if doctor.name in line
                and doctor.official_profile_url in line
            ]
            assert len(matching_lines) == 1
            line = matching_lines[0]
            assert hospital.name in line
            assert doctor.professional_title in line
            assert DEPARTMENT_LABELS[doctor.department_code] in line
            assert doctor.specialty in line
            assert doctor.source_checked_at.isoformat() in line
            assert f"下次复核日期：{latest_review.isoformat()}" in line
            assert "核验人：A" in line
