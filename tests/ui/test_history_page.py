import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import medical_insurance.ui.runtime as runtime
from medical_insurance.calculator import calculate_reimbursement
from medical_insurance.history import HistoryRepository
from medical_insurance.policy_loader import load_policy_package
from medical_insurance.policy_repository import PolicyRepository
from medical_insurance.regions import RegionCatalog
from medical_insurance.rules import match_policy_rule

PROJECT_ROOT = Path(__file__).resolve().parents[2]
HISTORY_PAGE = PROJECT_ROOT / "pages" / "3_测算记录.py"
ORIGINAL_DB_PATH = runtime.DEFAULT_DB_PATH


@pytest.fixture(autouse=True)
def _restore_runtime_database_path() -> None:
    runtime.DEFAULT_DB_PATH = ORIGINAL_DB_PATH
    yield
    runtime.DEFAULT_DB_PATH = ORIGINAL_DB_PATH


@pytest.fixture
def history_db(tmp_path: Path, make_input) -> Path:
    db_path = tmp_path / "history-page.db"
    package_root = PROJECT_ROOT / "tests" / "fixtures" / "policy_package"
    package = load_policy_package(package_root / "policies", package_root / "rules")
    policy_repository = PolicyRepository(db_path)
    policy_repository.import_package(package)
    data = make_input(
        insured_region_code="440100",
        treatment_region_code="320100",
        filing_type="referral",
        hospital_level="tertiary",
        settlement_date="2026-12-05",
        total_cost_fen=1_000_000,
    )
    match = match_policy_rule(
        data,
        policy_repository.list_rules(),
        policy_repository.list_rule_gaps(),
        RegionCatalog.from_file(PROJECT_ROOT / "data" / "catalog" / "regions.json"),
    )
    assert match.rule is not None
    result = calculate_reimbursement(data, match.rule)
    history_repository = HistoryRepository(db_path)
    history_repository.save(data, result, match.rule.id, match.rule.version)
    history_repository.save(data, result, match.rule.id, match.rule.version)
    return db_path


def _run_history_page(db_path: Path) -> AppTest:
    source = f"""
from pathlib import Path
import runpy

import medical_insurance.ui.runtime as runtime

runtime.DEFAULT_DB_PATH = Path({str(db_path)!r})
runpy.run_path({str(HISTORY_PAGE)!r}, run_name="__main__")
"""
    return AppTest.from_string(source).run(timeout=10)


def test_clear_requires_confirmation(history_db: Path) -> None:
    app = _run_history_page(history_db)

    assert app.checkbox(key="confirm_clear").value is False
    app.button(key="clear_history").click().run(timeout=10)

    assert "请先勾选确认" in "\n".join(item.value for item in app.warning)
    assert len(HistoryRepository(history_db).list_records()) == 2


def test_single_record_can_be_deleted(history_db: Path) -> None:
    records = HistoryRepository(history_db).list_records()
    app = _run_history_page(history_db)

    app.button(key=f"delete_history_{records[0].record_id}").click().run(timeout=10)

    remaining = HistoryRepository(history_db).list_records()
    assert len(remaining) == 1
    assert remaining[0].record_id == records[1].record_id


def test_confirmed_clear_removes_history_but_keeps_policies(
    history_db: Path,
) -> None:
    app = _run_history_page(history_db)
    with sqlite3.connect(history_db) as connection:
        policy_count_before = connection.execute(
            "SELECT COUNT(*) FROM policy_documents"
        ).fetchone()[0]

    app.checkbox(key="confirm_clear").check().run(timeout=10)
    app.button(key="clear_history").click().run(timeout=10)

    assert HistoryRepository(history_db).list_records() == []
    with sqlite3.connect(history_db) as connection:
        policy_count_after = connection.execute(
            "SELECT COUNT(*) FROM policy_documents"
        ).fetchone()[0]
    assert policy_count_before > 0
    assert policy_count_after == policy_count_before


def test_page_lists_anonymous_history_and_explains_storage(
    history_db: Path,
) -> None:
    app = _run_history_page(history_db)

    markdown_text = "\n".join(item.value for item in app.markdown)
    dataframe_text = "\n".join(str(item.value) for item in app.dataframe)

    assert "测算历史与政策库分开" in markdown_text
    assert "匿名" in markdown_text
    assert "guangzhou-referral-tertiary-fixture" in dataframe_text
    assert "个人负担合计" in dataframe_text
