from datetime import date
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

HOSPITALS = Path("tests/fixtures/hospitals")
MAP = Path("data/catalog/symptom_department_map.json")
EMERGENCY = Path("data/catalog/emergency_terms.json")
WEIGHTS = Path("data/catalog/recommendation_weights.json")


@pytest.fixture
def recommender() -> HospitalRecommender:
    return HospitalRecommender(
        catalog=HospitalCatalog.from_directory(
            HOSPITALS,
            Path("data/catalog/review_sources.json"),
        ),
        mapper=DepartmentMapper.from_file(MAP),
        emergency_detector=EmergencyDetector.from_file(EMERGENCY),
        config=RecommendationConfig.from_file(WEIGHTS),
    )


def test_recommender_never_crosses_city_boundaries(
    recommender: HospitalRecommender,
) -> None:
    response = recommender.recommend(
        RecommendationRequest(
            city_code="320100",
            description="最近胸闷心慌",
            as_of=date(2026, 12, 5),
        )
    )

    assert response.status == "no_hospital_evidence"
    assert response.hospitals == []


def test_ambiguous_department_blocks_ranking(
    recommender: HospitalRecommender,
) -> None:
    response = recommender.recommend(
        RecommendationRequest(
            city_code="110000",
            description="头晕",
            as_of=date(2026, 12, 5),
        )
    )

    assert response.status == "department_required"
    assert response.mapping.status == "ambiguous"
    assert response.hospitals == []


def test_emergency_blocks_ordinary_ranking(
    recommender: HospitalRecommender,
) -> None:
    response = recommender.recommend(
        RecommendationRequest(
            city_code="110000",
            description="突然持续胸痛并且呼吸困难",
            as_of=date(2026, 12, 5),
        )
    )

    assert response.status == "emergency_redirect"
    assert response.emergency.is_emergency is True
    assert response.hospitals == []
    assert "突然持续胸痛并且呼吸困难" not in response.model_dump_json()


def test_expired_hospital_is_not_a_current_candidate(
    recommender: HospitalRecommender,
) -> None:
    response = recommender.recommend(
        RecommendationRequest(
            city_code="110000",
            description="胸闷心慌",
            as_of=date(2028, 1, 1),
        )
    )

    assert response.status == "no_hospital_evidence"
    assert response.hospitals == []


def test_explicit_department_allows_ranking(
    recommender: HospitalRecommender,
) -> None:
    response = recommender.recommend(
        RecommendationRequest(
            city_code="110000",
            description="需要心血管专科咨询",
            department_code="cardiology",
            as_of=date(2026, 12, 5),
        )
    )

    assert response.status == "ranked"
    assert response.selected_department == "cardiology"
    assert response.hospitals[0].hospital.city_code == "110000"
    assert response.hospitals[0].score.total_or_comparable_points is not None
