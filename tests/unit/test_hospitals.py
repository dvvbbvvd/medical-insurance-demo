import json
import shutil
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from medical_insurance.hospitals import HospitalCatalog
from medical_insurance.models import HospitalEvidence

FIXTURES = Path("tests/fixtures/hospitals")
REVIEW_SOURCES = Path("data/catalog/review_sources.json")


def _specialty(
    source_id: str,
    designation: str,
    strength_summary: str = "",
    focus_terms: list[str] | None = None,
) -> dict[str, object]:
    return {
        "department_code": "cardiology",
        "department_name": "心血管内科",
        "designation": designation,
        "strength_summary": strength_summary,
        "focus_terms": focus_terms or [],
        "source": {
            "source_id": source_id,
            "institution": "测试医院",
            "url": "https://hospital.example/department",
            "title": f"测试科室来源 {source_id}",
            "published_at": None,
            "checked_at": "2026-12-01",
        },
    }


def _make_hospital(
    specialties: list[dict[str, object]],
) -> HospitalEvidence:
    return HospitalEvidence.model_validate(
        {
            "hospital_id": "model-test-hospital",
            "name": "测试医院",
            "city_code": "110000",
            "address": "北京市测试路 1 号",
            "hospital_level": "tertiary",
            "emergency_department": True,
            "official_site_url": "https://hospital.example",
            "grade_sources": [
                {
                    "source_id": "model-test-grade",
                    "institution": "测试卫生健康部门",
                    "url": "https://hospital.example/grade",
                    "title": "测试医院等级来源",
                    "published_at": None,
                    "checked_at": "2026-12-01",
                }
            ],
            "specialties": specialties,
            "doctors": [],
            "reviews": [],
            "checked_at": "2026-12-01",
            "next_review_at": "2027-12-01",
        }
    )


def test_same_department_allows_government_and_hospital_evidence() -> None:
    hospital = _make_hospital(
        specialties=[
            _specialty(
                "specialty-national",
                "national_key_specialty",
                "冠心病国家临床重点专科",
                ["冠心病"],
            ),
            _specialty(
                "specialty-center",
                "hospital_distinctive_center",
                "医院官网设有冠心病介入诊疗中心",
                ["冠心病", "介入治疗"],
            ),
        ]
    )

    assert len(hospital.specialties) == 2
    assert (
        hospital.specialties[1].designation.value
        == "hospital_distinctive_center"
    )
    assert hospital.specialties[1].focus_terms == ["冠心病", "介入治疗"]


def test_legacy_specialty_without_new_fields_still_loads() -> None:
    hospital = _make_hospital(
        specialties=[_specialty("legacy-specialty", "national_key_specialty")]
    )

    assert hospital.specialties[0].strength_summary == ""
    assert hospital.specialties[0].focus_terms == []


def test_duplicate_department_designation_and_url_is_rejected() -> None:
    with pytest.raises(ValidationError, match="同一科室、证据类型和 URL 不能重复"):
        _make_hospital(
            specialties=[
                _specialty("duplicate-a", "provincial_key_specialty"),
                _specialty("duplicate-b", "provincial_key_specialty"),
            ]
        )


def test_duplicate_source_id_across_grade_and_strength_is_rejected() -> None:
    specialty = _specialty("model-test-grade", "national_key_specialty")

    with pytest.raises(ValidationError, match="来源 ID 必须唯一"):
        _make_hospital(specialties=[specialty])


def test_hospital_self_reported_strength_requires_summary() -> None:
    with pytest.raises(ValidationError, match="医院官网自述优势必须填写优势摘要"):
        _make_hospital(
            specialties=[
                _specialty("hospital-center", "hospital_distinctive_center")
            ]
        )


def test_review_rating_cannot_exceed_its_scale() -> None:
    from medical_insurance.models import ReviewEvidence, ReviewScope

    with pytest.raises(ValidationError, match="评价分值不能超过评分量程"):
        ReviewEvidence(
            platform="dianping",
            source_url="https://example.com/reviews/1",
            rating="4.8",
            rating_scale="4",
            review_count=30,
            collected_at=date(2026, 12, 1),
            scope=ReviewScope.hospital,
            department_code=None,
        )


def test_department_review_requires_department_code() -> None:
    from medical_insurance.models import ReviewEvidence, ReviewScope

    with pytest.raises(ValidationError, match="科室评价必须填写科室代码"):
        ReviewEvidence(
            platform="dianping",
            source_url="https://example.com/reviews/1",
            rating="4.8",
            rating_scale="5",
            review_count=30,
            collected_at=date(2026, 12, 1),
            scope=ReviewScope.department,
            department_code=None,
        )


def test_catalog_loads_valid_fixture() -> None:
    catalog = HospitalCatalog.from_directory(FIXTURES, REVIEW_SOURCES)

    hospital = catalog.get("fixture-beijing-a")
    assert {
        item.hospital_id for item in catalog.for_city("110000")
    } == {"fixture-beijing-a", "fixture-beijing-b"}
    assert hospital.name == "测试医院甲"
    assert hospital.reviews[0].review_count == 120


def test_catalog_rejects_an_unapproved_review_platform(tmp_path: Path) -> None:
    package = tmp_path / "hospitals"
    shutil.copytree(FIXTURES, package)
    path = package / "110000.json"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            '"platform": "dianping"',
            '"platform": "unknown"',
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="评价平台不在白名单"):
        HospitalCatalog.from_directory(package, REVIEW_SOURCES)


def test_catalog_rejects_duplicate_doctor_ids(tmp_path: Path) -> None:
    package = tmp_path / "hospitals"
    package.mkdir()
    payload = json.loads((FIXTURES / "110000.json").read_text(encoding="utf-8"))
    duplicate = json.loads(json.dumps(payload["hospitals"][0]))
    duplicate["hospital_id"] = "fixture-beijing-c"
    duplicate["name"] = "测试医院丙"
    payload["hospitals"].append(duplicate)
    (package / "110000.json").write_text(
        json.dumps(payload, ensure_ascii=False),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="医生 ID 必须唯一"):
        HospitalCatalog.from_directory(package, REVIEW_SOURCES)


def test_catalog_rejects_hospital_after_its_review_due_date(tmp_path: Path) -> None:
    package = tmp_path / "hospitals"
    package.mkdir()
    payload = json.loads((FIXTURES / "110000.json").read_text(encoding="utf-8"))
    payload["hospitals"][0]["next_review_at"] = "2026-11-30"
    (package / "110000.json").write_text(
        json.dumps(payload, ensure_ascii=False),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="复查日期不能早于核验日期"):
        HospitalCatalog.from_directory(package, REVIEW_SOURCES)


def test_catalog_rejects_a_file_for_another_city(tmp_path: Path) -> None:
    package = tmp_path / "hospitals"
    package.mkdir()
    shutil.copy(FIXTURES / "110000.json", package / "120000.json")

    with pytest.raises(ValueError, match="医院城市代码与文件名不一致"):
        HospitalCatalog.from_directory(package, REVIEW_SOURCES)
