from pathlib import Path

from medical_insurance.policy_loader import load_policy_package
from medical_insurance.policy_repository import PolicyRepository


def test_imported_package_can_be_read_back(tmp_path: Path) -> None:
    package = load_policy_package(Path("data/policies"), Path("data/rules"))
    repo = PolicyRepository(tmp_path / "demo.db")
    summary = repo.import_package(package)
    assert summary.document_count == len(package.documents)
    assert summary.rule_count == len(package.rules)
    assert len(repo.list_search_units()) >= len(package.documents)
    assert repo.get_package_info().version == package.manifest.version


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
