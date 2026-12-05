from pathlib import Path

import pytest

from medical_insurance.database import connect, initialize_database
from medical_insurance.policy_loader import load_policy_package
from medical_insurance.policy_repository import PolicyRepository


def load_fixture_package():
    package_root = Path("tests/fixtures/policy_package")
    return load_policy_package(
        package_root / "policies",
        package_root / "rules",
    )


def test_imported_package_can_be_read_back(tmp_path: Path) -> None:
    package = load_policy_package(Path("data/policies"), Path("data/rules"))
    repo = PolicyRepository(tmp_path / "demo.db")
    summary = repo.import_package(package)
    assert summary.document_count == len(package.documents)
    assert summary.rule_count == len(package.rules)
    assert len(repo.list_search_units()) >= len(package.documents)
    assert repo.get_package_info().version == package.manifest.version
    assert repo.get_package_info().data_checked_at == package.data_checked_at


def test_second_import_replaces_package_without_losing_sections(tmp_path: Path) -> None:
    from medical_insurance.policy_loader import load_policy_package

    package = load_policy_package(Path("data/policies"), Path("data/rules"))
    repo = PolicyRepository(tmp_path / "demo.db")
    repo.import_package(package)
    first_counts = (
        len(repo.list_search_units()),
        len(repo.list_rules()),
    )
    repo.import_package(package)
    second_counts = (
        len(repo.list_search_units()),
        len(repo.list_rules()),
    )
    assert second_counts == first_counts
    assert repo.get_package_info().version == package.manifest.version


def test_reinitialization_keeps_legacy_history(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    initialize_database(db_path)
    connection = connect(db_path)
    connection.execute(
        "INSERT INTO calculation_history "
        "(created_at, input_json, result_json, rule_id, policy_version) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            "2026-11-30T10:00:00",
            '{"legacy_fixture": true}',
            '{"legacy_fixture": true}',
            "demo-long-term",
            "1.0.0",
        ),
    )
    connection.commit()
    connection.close()

    initialize_database(db_path)
    connection = connect(db_path)
    row = connection.execute(
        "SELECT rule_id FROM calculation_history"
    ).fetchone()
    connection.close()

    assert row["rule_id"] == "demo-long-term"


def test_repository_lists_imported_regions_and_rule_gaps(tmp_path: Path) -> None:
    package = load_fixture_package()
    repository = PolicyRepository(tmp_path / "fixture.db")

    repository.import_package(package)

    assert {region.code for region in repository.list_regions()} == {
        "440000",
        "440100",
    }
    assert [gap.region_code for gap in repository.list_rule_gaps()] == ["440100"]


def test_canonical_rule_without_legacy_fields_round_trips(tmp_path: Path) -> None:
    package = load_fixture_package()
    canonical_rule = package.rules[0].model_copy(
        update={
            "filing_type": None,
            "source_document_id": "",
            "source_anchor": "",
            "insured_region_code": "",
            "treatment_region_code": "",
        }
    )
    package = package.model_copy(update={"rules": [canonical_rule]})
    repository = PolicyRepository(tmp_path / "canonical-rule.db")

    repository.import_package(package)

    assert repository.list_rules() == [canonical_rule]


def test_pending_effective_date_survives_repository_round_trip(
    tmp_path: Path,
    make_document,
) -> None:
    package = load_fixture_package()
    document = make_document(
        id="pending-date-document",
        effective_date_status="pending_verification",
        effective_from=None,
        effective_to=None,
    )
    package = package.model_copy(
        update={
            "documents": [document],
            "rules": [],
            "rule_gaps": [],
        }
    )
    repository = PolicyRepository(tmp_path / "pending-date.db")

    repository.import_package(package)

    saved_document = repository.get_document(document.id)
    assert saved_document is not None
    assert saved_document.effective_from is None
    assert saved_document.effective_date_status == "pending_verification"
    search_unit = repository.list_search_units()[0]
    assert search_unit.effective_from is None
    assert search_unit.effective_date_status == "pending_verification"


def test_failed_import_rolls_back_new_policy_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = load_fixture_package()
    repository = PolicyRepository(tmp_path / "atomic.db")
    repository.import_package(package)
    original_rules = repository.list_rules()

    def fail_insert(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("模拟规则写入失败")

    monkeypatch.setattr(
        PolicyRepository,
        "_insert_rule",
        staticmethod(fail_insert),
    )
    with pytest.raises(RuntimeError, match="模拟规则写入失败"):
        repository.import_package(package)

    assert repository.list_rules() == original_rules
    assert {region.code for region in repository.list_regions()} == {
        "440000",
        "440100",
    }
