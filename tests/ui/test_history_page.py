import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import medical_insurance.config as config_module
import medical_insurance.history as history_module
import medical_insurance.ui.runtime as runtime
from medical_insurance.calculator import (
    calculate_reimbursement,
    calculate_reimbursement_range,
    calculate_rough_reimbursement_range,
)
from medical_insurance.config import HISTORY_STORAGE_MODE
from medical_insurance.history import HISTORY_STORAGE_MODE as HISTORY_MODULE_MODE
from medical_insurance.history import HistoryRepository
from medical_insurance.policy_loader import load_policy_package
from medical_insurance.policy_repository import PolicyRepository
from medical_insurance.regions import RegionCatalog
from medical_insurance.rules import match_policy_rule

PROJECT_ROOT = Path(__file__).resolve().parents[2]
HISTORY_PAGE = PROJECT_ROOT / "pages" / "3_测算记录.py"
ORIGINAL_DB_PATH = runtime.DEFAULT_DB_PATH
ORIGINAL_SQLITE_LIST_RECORDS = history_module.SQLiteHistoryRepository.list_records


@pytest.fixture(autouse=True)
def _restore_runtime_database_path() -> None:
    runtime.DEFAULT_DB_PATH = ORIGINAL_DB_PATH
    config_module.HISTORY_STORAGE_MODE = HISTORY_STORAGE_MODE
    history_module.HISTORY_STORAGE_MODE = HISTORY_MODULE_MODE
    history_module.SQLiteHistoryRepository.list_records = (
        ORIGINAL_SQLITE_LIST_RECORDS
    )
    yield
    runtime.DEFAULT_DB_PATH = ORIGINAL_DB_PATH
    config_module.HISTORY_STORAGE_MODE = HISTORY_STORAGE_MODE
    history_module.HISTORY_STORAGE_MODE = HISTORY_MODULE_MODE
    history_module.SQLiteHistoryRepository.list_records = (
        ORIGINAL_SQLITE_LIST_RECORDS
    )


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


def _run_history_page(
    db_path: Path,
    *,
    mode: str = "local",
    seed_session_from_sqlite: bool = False,
    reject_sqlite_history_reads: bool = False,
) -> AppTest:
    seed_source = ""
    if seed_session_from_sqlite:
        seed_source = f"""
import streamlit as st

records = history_module.SQLiteHistoryRepository(Path({str(db_path)!r})).list_records()
st.session_state[history_module.SESSION_HISTORY_KEY] = records
"""
    reject_reads_source = ""
    if reject_sqlite_history_reads:
        reject_reads_source = """
def _unexpected_sqlite_read(self):
    raise AssertionError("会话模式不得读取 SQLite 测算历史")

history_module.SQLiteHistoryRepository.list_records = _unexpected_sqlite_read
"""
    source = f"""
from pathlib import Path
import runpy

import medical_insurance.config as config_module
import medical_insurance.history as history_module
import medical_insurance.ui.runtime as runtime

config_module.HISTORY_STORAGE_MODE = {mode!r}
history_module.HISTORY_STORAGE_MODE = {mode!r}
runtime.DEFAULT_DB_PATH = Path({str(db_path)!r})
{seed_source}
{reject_reads_source}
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


def test_history_page_shows_range_bounds_and_candidate_details(
    history_db: Path,
    make_input,
    make_rule,
    make_document,
) -> None:
    data = make_input(
        insured_region_code="440100",
        treatment_region_code="320100",
        total_cost_fen=100_000,
    )
    high = make_rule(id="range-high", reimbursement_rate="0.90")
    low = make_rule(id="range-low", reimbursement_rate="0.60")
    result = calculate_reimbursement_range(
        data,
        [high, low],
        {"demo-filing": make_document()},
        missing_conditions=["缴费档次"],
    )
    HistoryRepository(history_db).save(data, result, high)

    app = _run_history_page(history_db)

    visible_text = "\n".join(
        block.value
        for block in [
            *app.markdown,
            *app.caption,
            *app.info,
        ]
    )
    dataframe_text = "\n".join(str(item.value) for item in app.dataframe)
    assert not app.exception
    assert "基金预计支付" in visible_text
    assert "个人负担预计" in visible_text
    assert "range-high" in dataframe_text
    assert "range-low" in dataframe_text


def test_history_page_shows_rough_estimate_formula_and_limitations(
    history_db: Path,
    make_input,
) -> None:
    data = make_input(
        insured_region_code="120000",
        treatment_region_code="110000",
        total_cost_fen=1_200_000,
        full_self_pay_fen=120_000,
        partial_first_self_pay_fen=60_000,
    )
    result = calculate_rough_reimbursement_range(data)
    HistoryRepository(history_db).save(data, result)

    app = _run_history_page(history_db)

    visible_text = "\n".join(
        block.value
        for block in [
            *app.markdown,
            *app.caption,
            *app.info,
        ]
    )
    dataframe_text = "\n".join(str(item.value) for item in app.dataframe)

    assert not app.exception
    assert "课程演示粗估" in visible_text
    assert "¥4,080.00 – ¥7,140.00" in visible_text
    assert "政策范围内费用 × 40%" in visible_text
    assert "未考虑起付线" in visible_text
    assert "个人负担合计" in dataframe_text
    assert "``" not in visible_text


@pytest.mark.parametrize("mode", ["session", "public"])
def test_session_mode_lists_current_records_without_reading_sqlite(
    history_db: Path,
    mode: str,
) -> None:
    app = _run_history_page(
        history_db,
        mode=mode,
        seed_session_from_sqlite=True,
        reject_sqlite_history_reads=True,
    )

    visible_text = "\n".join(
        block.value
        for block in [
            *app.markdown,
            *app.caption,
            *app.info,
        ]
    )
    dataframe_text = "\n".join(str(item.value) for item in app.dataframe)

    assert not app.exception
    assert "guangzhou-referral-tertiary-fixture" in dataframe_text
    assert "当前浏览器会话" in visible_text
    assert "刷新后可能丢失" in visible_text
    assert "只在本机 SQLite" not in visible_text


@pytest.mark.parametrize("mode", ["session", "public"])
def test_history_uses_real_rule_boundary_disclaimer(
    history_db: Path,
    mode: str,
) -> None:
    app = _run_history_page(
        history_db,
        mode=mode,
        seed_session_from_sqlite=True,
        reject_sqlite_history_reads=True,
    )

    visible_text = "\n".join(
        block.value for block in [*app.markdown, *app.info]
    )

    assert "官方规则" in visible_text
    assert "条件不足" in visible_text
    assert "课程演示粗估" in visible_text
    assert "不会生成金额" not in visible_text
    assert "虚构演示规则快照" not in visible_text
