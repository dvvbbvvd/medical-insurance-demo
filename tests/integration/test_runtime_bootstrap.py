from pathlib import Path

import medical_insurance.ui.runtime as runtime
from medical_insurance.policy_loader import load_policy_package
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


def test_bootstrap_policy_database_replaces_a_stale_package_version(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "stale.db"
    package = load_policy_package(
        PROJECT_ROOT / "data" / "policies",
        PROJECT_ROOT / "data" / "rules",
    )
    stale_package = package.model_copy(
        update={
            "manifest": package.manifest.model_copy(
                update={"version": "0.9.0"}
            )
        }
    )
    PolicyRepository(db_path).import_package(stale_package)

    bootstrap_policy_database(
        db_path,
        PROJECT_ROOT / "data" / "policies",
        PROJECT_ROOT / "data" / "rules",
    )

    imported = PolicyRepository(db_path).get_package_info()
    assert imported is not None
    assert imported.version == "1.5.0"


def test_hospital_validation_failure_keeps_policy_services_available(
    tmp_path: Path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "policy-only.db"
    bootstrap_policy_database(
        db_path,
        PROJECT_ROOT / "data" / "policies",
        PROJECT_ROOT / "data" / "rules",
    )
    monkeypatch.setattr(runtime, "DEFAULT_DB_PATH", db_path)

    def fail_catalog_loading(*args, **kwargs):
        raise ValueError("invalid hospital evidence")

    monkeypatch.setattr(
        runtime.HospitalCatalog,
        "from_directory",
        fail_catalog_loading,
    )

    application_runtime = runtime.get_runtime()

    assert application_runtime.hospital_recommender is None
    assert "政策检索与报销测算仍可使用" in application_runtime.hospital_error
    assert application_runtime.repository.get_package_info() is not None
    assert application_runtime.search_service.search("异地就医备案")
