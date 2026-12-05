from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from medical_insurance.models import HospitalEvidence
from medical_insurance.recommendation import RecommendationConfig, score_hospital

WEIGHTS = Path("data/catalog/recommendation_weights.json")


@pytest.fixture
def make_hospital() -> Callable[..., HospitalEvidence]:
    def factory(**overrides: object) -> HospitalEvidence:
        values: dict[str, object] = {
            "hospital_id": "fixture-beijing-a",
            "name": "测试医院甲",
            "city_code": "110000",
            "address": "北京市测试路 1 号",
            "hospital_level": "tertiary",
            "emergency_department": True,
            "official_site_url": "https://example.com/hospital-a",
            "grade_sources": [
                {
                    "source_id": "fixture-grade-a",
                    "institution": "测试卫生健康部门",
                    "url": "https://example.com/grade-a",
                    "title": "测试医院等级来源",
                    "published_at": "2025-01-01",
                    "checked_at": "2026-12-01",
                }
            ],
            "specialties": [
                {
                    "department_code": "cardiology",
                    "department_name": "心血管内科",
                    "designation": "national_key_specialty",
                    "source": {
                        "source_id": "fixture-specialty-a",
                        "institution": "测试卫生健康部门",
                        "url": "https://example.com/specialty-a",
                        "title": "测试重点专科来源",
                        "published_at": "2025-01-01",
                        "checked_at": "2026-12-01",
                    },
                }
            ],
            "doctors": [
                {
                    "doctor_id": "fixture-doctor-a",
                    "name": "测试医生甲",
                    "professional_title": "主任医师",
                    "department_code": "cardiology",
                    "specialty": "冠心病、胸闷和心慌",
                    "official_profile_url": "https://example.com/doctor-a",
                    "source_checked_at": "2026-12-01",
                }
            ],
            "reviews": [],
            "checked_at": "2026-12-01",
            "next_review_at": "2027-12-01",
        }
        values.update(overrides)
        review_count = values.pop("review_count", None)
        rating = values.pop("rating", None)
        if review_count is not None:
            values["reviews"] = [
                {
                    "platform": "dianping",
                    "source_url": "https://example.com/reviews-a",
                    "rating": rating,
                    "rating_scale": "5",
                    "review_count": review_count,
                    "collected_at": "2026-12-05",
                    "scope": "hospital",
                    "department_code": None,
                }
            ]
        doctor_checked_at = values.pop("doctor_checked_at", None)
        if doctor_checked_at is not None:
            values["doctors"] = [
                {
                    **values["doctors"][0],
                    "source_checked_at": doctor_checked_at,
                }
            ]
        return HospitalEvidence.model_validate(values)

    return factory


def test_tertiary_specialty_chief_doctor_and_no_reviews(
    make_hospital: Callable[..., HospitalEvidence],
) -> None:
    config = RecommendationConfig.from_file(WEIGHTS)

    result = score_hospital(
        make_hospital(),
        department_code="cardiology",
        symptom_terms=["胸闷"],
        as_of=date(2026, 12, 5),
        config=config,
    )

    assert result.official_points == 35
    assert result.doctor_points == 30
    assert result.review_status == "insufficient"
    assert result.review_points is None
    assert result.total_or_comparable_points == pytest.approx(86.7)


def test_large_moderate_sample_is_scored_but_single_review_is_insufficient(
    make_hospital: Callable[..., HospitalEvidence],
) -> None:
    config = RecommendationConfig.from_file(WEIGHTS)
    first = score_hospital(
        make_hospital(review_count=1, rating="5.0"),
        "cardiology",
        ["胸闷"],
        date(2026, 12, 5),
        config,
    )
    second = score_hospital(
        make_hospital(review_count=120, rating="3.8"),
        "cardiology",
        ["胸闷"],
        date(2026, 12, 5),
        config,
    )

    assert first.review_status == "insufficient"
    assert first.review_points is None
    assert second.review_status == "sufficient"
    assert second.review_points is not None
    assert second.review_points > 0
    assert second.total_or_comparable_points is not None


def test_stale_doctor_evidence_has_no_doctor_score(
    make_hospital: Callable[..., HospitalEvidence],
) -> None:
    config = RecommendationConfig.from_file(WEIGHTS)

    result = score_hospital(
        make_hospital(doctor_checked_at="2024-01-01"),
        "cardiology",
        ["胸闷"],
        date(2026, 12, 5),
        config,
    )

    assert result.doctor_status == "insufficient"
    assert result.doctor_points is None
    assert result.total_or_comparable_points is None


def test_expired_review_is_not_used(
    make_hospital: Callable[..., HospitalEvidence],
) -> None:
    config = RecommendationConfig.from_file(WEIGHTS)

    result = score_hospital(
        make_hospital(review_count=120, rating="3.8"),
        "cardiology",
        ["胸闷"],
        date(2027, 12, 6),
        config,
    )

    assert result.review_status == "insufficient"
    assert result.review_points is None
