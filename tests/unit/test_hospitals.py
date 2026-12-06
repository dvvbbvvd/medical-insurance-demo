import json
import shutil
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from medical_insurance.hospitals import HospitalCatalog

FIXTURES = Path("tests/fixtures/hospitals")
REVIEW_SOURCES = Path("data/catalog/review_sources.json")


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
