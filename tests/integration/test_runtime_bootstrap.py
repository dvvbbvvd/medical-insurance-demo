from pathlib import Path

from medical_insurance.policy_repository import PolicyRepository
from medical_insurance.ui.runtime import bootstrap_policy_database

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_bootstrap_policy_database_populates_an_empty_database(tmp_path: Path) -> None:
    db_path = tmp_path / "demo.db"

    bootstrap_policy_database(
        db_path,
        PROJECT_ROOT / "data" / "policies",
        PROJECT_ROOT / "data" / "rules",
    )

    repository = PolicyRepository(db_path)
    package = repository.get_package_info()

    assert package is not None
    assert {"110000", "330000"}.issubset(package.regions)
    assert repository.list_search_units()
