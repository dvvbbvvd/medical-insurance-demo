from datetime import date
from pathlib import Path

import pytest

from medical_insurance.emergency import EmergencyDetector
from medical_insurance.hospitals import HospitalCatalog
from medical_insurance.models import DesignationKind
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
    assert response.fallback_hospitals == []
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
    assert response.fallback_hospitals == []


def test_symptom_matched_strength_ranks_before_higher_unmatched_score() -> None:
    base_catalog = HospitalCatalog.from_directory(
        HOSPITALS,
        Path("data/catalog/review_sources.json"),
    )
    base = base_catalog.get("fixture-beijing-a").model_copy(deep=True)

    hospital_a = base.model_copy(deep=True)
    hospital_a.hospital_id = "rank-strength-a"
    hospital_a.name = "测试医院甲"
    source_a = hospital_a.specialties[0].source.model_copy(
        update={
            "source_id": "rank-strength-a-source",
            "url": "https://example.com/rank-strength-a",
        }
    )
    hospital_a.specialties = [
        hospital_a.specialties[0].model_copy(
            update={
                "designation": DesignationKind.hospital_distinctive_center,
                "strength_summary": "医院官网设有胸闷专病中心",
                "focus_terms": ["胸闷"],
                "source": source_a,
            }
        )
    ]
    hospital_a.doctors = [
        hospital_a.doctors[0].model_copy(
            update={
                "doctor_id": "rank-strength-a-doctor",
                "official_profile_url": "https://example.com/rank-strength-a-doctor",
            }
        )
    ]
    hospital_a.reviews = []

    hospital_b = base.model_copy(deep=True)
    hospital_b.hospital_id = "rank-strength-b"
    hospital_b.name = "测试医院乙"
    hospital_b.official_site_url = "https://example.com/rank-strength-b"
    hospital_b.grade_sources = [
        hospital_b.grade_sources[0].model_copy(
            update={
                "source_id": "rank-strength-b-grade",
                "url": "https://example.com/rank-strength-b-grade",
            }
        )
    ]
    hospital_b.specialties = [
        hospital_b.specialties[0].model_copy(
            update={
                "strength_summary": "肺炎国家临床重点专科",
                "focus_terms": ["肺炎"],
                "source": hospital_b.specialties[0].source.model_copy(
                    update={
                        "source_id": "rank-strength-b-source-1",
                        "url": "https://example.com/rank-strength-b-source-1",
                    }
                ),
            }
        ),
        hospital_b.specialties[0].model_copy(
            update={
                "strength_summary": "肺部感染国家临床重点专科",
                "focus_terms": ["肺炎"],
                "source": hospital_b.specialties[0].source.model_copy(
                    update={
                        "source_id": "rank-strength-b-source-2",
                        "url": "https://example.com/rank-strength-b-source-2",
                    }
                ),
            }
        ),
    ]
    hospital_b.doctors = [
        hospital_b.doctors[0].model_copy(
            update={
                "doctor_id": "rank-strength-b-doctor",
                "specialty": "高血压",
                "official_profile_url": "https://example.com/rank-strength-b-doctor",
            }
        )
    ]
    hospital_b.reviews = []

    recommender = HospitalRecommender(
        catalog=HospitalCatalog([hospital_a, hospital_b]),
        mapper=DepartmentMapper.from_file(MAP),
        emergency_detector=EmergencyDetector.from_file(EMERGENCY),
        config=RecommendationConfig.from_file(WEIGHTS),
    )

    response = recommender.recommend(
        RecommendationRequest(
            city_code="110000",
            description="最近胸闷",
            department_code="cardiology",
            as_of=date(2026, 12, 5),
        )
    )

    assert response.hospitals[0].hospital.name == "测试医院甲"
    assert response.hospitals[0].score.distinctive_match_level == "symptom"
    assert (
        response.hospitals[0].score.total_or_comparable_points
        < response.hospitals[1].score.total_or_comparable_points
    )


def test_missing_department_returns_same_city_fallback(
    recommender: HospitalRecommender,
) -> None:
    response = recommender.recommend(
        RecommendationRequest(
            city_code="110000",
            description="需要神经内科咨询",
            department_code="neurology",
            as_of=date(2026, 12, 5),
        )
    )

    assert response.status == "same_city_fallback"
    assert response.hospitals == []
    assert len(response.fallback_hospitals) == 2
    assert {item.city_code for item in response.fallback_hospitals} == {"110000"}
    assert [item.name for item in response.fallback_hospitals] == [
        "测试医院甲",
        "测试医院乙",
    ]
    assert response.message == "该科室的医生匹配尚未核验；以下仅列出同城已核验医院。"


def test_expired_department_doctor_uses_fallback(
    recommender: HospitalRecommender,
) -> None:
    response = recommender.recommend(
        RecommendationRequest(
            city_code="110000",
            description="需要呼吸内科咨询",
            department_code="respiratory",
            as_of=date(2026, 12, 5),
        )
    )

    assert response.status == "same_city_fallback"
    assert response.hospitals == []


def test_invalid_department_returns_no_hospitals(
    recommender: HospitalRecommender,
) -> None:
    response = recommender.recommend(
        RecommendationRequest(
            city_code="110000",
            description="需要专科咨询",
            department_code="not-a-department",
            as_of=date(2026, 12, 5),
        )
    )

    assert response.status == "department_required"
    assert response.hospitals == []
    assert response.fallback_hospitals == []


def test_direct_department_coverage_uses_current_doctor_evidence(
    recommender: HospitalRecommender,
) -> None:
    assert recommender.direct_department_coverage(
        "110000",
        ["cardiology", "respiratory", "neurology"],
        date(2026, 12, 5),
    ) == (1, 3)


def test_direct_department_coverage_does_not_cross_cities(
    recommender: HospitalRecommender,
) -> None:
    assert recommender.direct_department_coverage(
        "320100",
        ["cardiology"],
        date(2026, 12, 5),
    ) == (0, 1)
