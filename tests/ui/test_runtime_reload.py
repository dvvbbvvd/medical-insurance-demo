from pathlib import Path

import medical_insurance.ui.runtime as runtime
from medical_insurance.policy_loader import load_policy_package
from medical_insurance.policy_repository import PolicyRepository

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_runtime_services_are_rebuilt_for_each_script_run(
    tmp_path: Path,
    monkeypatch,
) -> None:
    db_path = tmp_path / "runtime-reload.db"
    package = load_policy_package(
        PROJECT_ROOT / "data" / "policies",
        PROJECT_ROOT / "data" / "rules",
    )
    PolicyRepository(db_path).import_package(package)

    monkeypatch.setattr(runtime, "DEFAULT_DB_PATH", db_path)

    first_runtime = runtime.get_runtime()
    second_runtime = runtime.get_runtime()

    assert first_runtime is not second_runtime
