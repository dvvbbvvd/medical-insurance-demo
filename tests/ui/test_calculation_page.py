from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

import medical_insurance.ui.runtime as runtime
from medical_insurance.history import HistoryRepository
from medical_insurance.models import CalculationResult
from medical_insurance.policy_loader import load_policy_package
from medical_insurance.policy_repository import PolicyRepository
from medical_insurance.ui.charts import build_cost_breakdown_chart
from medical_insurance.ui.formatting import parse_yuan_to_fen

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CALCULATION_PAGE = PROJECT_ROOT / "pages" / "2_报销测算.py"
ORIGINAL_DB_PATH = runtime.DEFAULT_DB_PATH
ORIGINAL_HISTORY_SAVE = HistoryRepository.save


@pytest.fixture(autouse=True)
def _restore_test_globals() -> None:
    runtime.DEFAULT_DB_PATH = ORIGINAL_DB_PATH
    runtime.get_runtime.clear()
    HistoryRepository.save = ORIGINAL_HISTORY_SAVE
    yield
    runtime.DEFAULT_DB_PATH = ORIGINAL_DB_PATH
    runtime.get_runtime.clear()
    HistoryRepository.save = ORIGINAL_HISTORY_SAVE


@pytest.fixture
def calculation_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "calculation-page.db"
    package = load_policy_package(
        PROJECT_ROOT / "data" / "policies",
        PROJECT_ROOT / "data" / "rules",
    )
    PolicyRepository(db_path).import_package(package)
    return db_path


def _run_calculation_page(
    db_path: Path,
    *,
    fail_history_save: bool = False,
) -> AppTest:
    save_patch = ""
    if fail_history_save:
        save_patch = """
from medical_insurance.history import HistoryRepository

def fail_save(*args, **kwargs):
    raise sqlite3.OperationalError("模拟数据库写入失败")

HistoryRepository.save = fail_save
"""
    source = f"""
from pathlib import Path
import runpy
import sqlite3

import medical_insurance.ui.runtime as runtime

runtime.DEFAULT_DB_PATH = Path({str(db_path)!r})
runtime.get_runtime.clear()
{save_patch}
runpy.run_path({str(CALCULATION_PAGE)!r}, run_name="__main__")
"""
    return AppTest.from_string(source).run(timeout=10)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0", 0),
        ("12", 1_200),
        ("12.3", 1_230),
        ("12.34", 1_234),
        (" 1234.50 ", 123_450),
    ],
)
def test_parse_yuan_to_fen_accepts_decimal_yuan(
    value: str,
    expected: int,
) -> None:
    assert parse_yuan_to_fen(value) == expected


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("", "金额不能为空"),
        ("   ", "金额不能为空"),
        ("-1", "金额不能为负"),
        ("-0.01", "金额不能为负"),
        ("12.345", "金额最多保留两位小数"),
        ("1e3", "金额格式不正确"),
        (".5", "金额格式不正确"),
        ("1,000", "金额格式不正确"),
        ("NaN", "金额格式不正确"),
    ],
)
def test_parse_yuan_to_fen_rejects_invalid_amount(
    value: str,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        parse_yuan_to_fen(value)


def test_parse_yuan_to_fen_does_not_use_float_rounding() -> None:
    assert parse_yuan_to_fen("0.29") == int(Decimal("0.29") * 100)


def test_cost_breakdown_chart_reconciles_to_total_cost(
    make_result_bundle,
) -> None:
    data, result, _, _ = make_result_bundle()

    figure = build_cost_breakdown_chart(result)
    trace = figure.data[0]

    assert isinstance(result, CalculationResult)
    assert figure.data[0].type == "pie"
    assert set(trace.labels) == {
        "基本医保支付",
        "目录外全自费",
        "乙类先自付",
        "起付线",
        "个人比例分担",
        "限额截断",
    }
    assert sum(trace.values) == data.total_cost_fen
    assert figure.layout.title.text == "费用构成（课程演示）"


def test_default_demo_calculates_and_shows_explainable_result(
    calculation_db: Path,
) -> None:
    app = _run_calculation_page(calculation_db)
    app.button(key="calculate").click().run(timeout=10)

    markdown_text = "\n".join(item.value for item in app.markdown)
    warnings = "\n".join(item.value for item in app.warning)
    dataframes = "\n".join(str(item.value) for item in app.dataframe)

    assert not app.exception
    result = app.session_state["calculation_result"]
    assert result.basic_payment_fen >= 0
    assert "个人负担合计" in markdown_text
    assert "政策依据" in markdown_text
    assert "政策范围内费用" in dataframes
    assert "比例计算" in dataframes
    assert "课程演示" in warnings
    assert "年度限额" in warnings
    assert len(app.get("plotly_chart")) == 1
    assert app.button(key="view_policy_source").label == "查看相关政策原文"
    assert len(HistoryRepository(calculation_db).list_records()) == 1


def test_calculation_regions_exclude_official_only_regions(
    calculation_db: Path,
) -> None:
    app = _run_calculation_page(calculation_db)

    insured_options = app.selectbox(key="insured_region_code").options
    treatment_options = app.selectbox(key="treatment_region_code").options
    info_text = "\n".join(item.value for item in app.info)

    assert not app.exception
    assert insured_options == [
        "DEMO-A（演示参保地 A）",
        "DEMO-B（演示就医地 B）",
    ]
    assert treatment_options == insured_options
    assert not any("北京" in option or "浙江" in option for option in insured_options)
    assert "北京、浙江当前仅提供官方政策检索，不提供真实金额测算" in info_text


def test_negative_amount_clears_previous_result(
    calculation_db: Path,
) -> None:
    app = _run_calculation_page(calculation_db)
    app.button(key="calculate").click().run(timeout=10)
    assert "calculation_result" in app.session_state

    app.text_input(key="total_cost_yuan").set_value("-1")
    app.button(key="calculate").click().run(timeout=10)

    assert "金额不能为负" in "\n".join(item.value for item in app.error)
    assert "calculation_result" not in app.session_state


@pytest.mark.parametrize(
    ("field_key", "value", "message"),
    [
        ("total_cost_yuan", "12.345", "金额最多保留两位小数"),
        ("total_cost_yuan", "", "金额不能为空"),
    ],
)
def test_invalid_amount_format_does_not_calculate(
    calculation_db: Path,
    field_key: str,
    value: str,
    message: str,
) -> None:
    app = _run_calculation_page(calculation_db)
    app.text_input(key=field_key).set_value(value)
    app.button(key="calculate").click().run(timeout=10)

    assert message in "\n".join(item.value for item in app.error)
    assert "calculation_result" not in app.session_state


def test_self_pay_total_above_total_cost_is_rejected(
    calculation_db: Path,
) -> None:
    app = _run_calculation_page(calculation_db)
    app.text_input(key="total_cost_yuan").set_value("100")
    app.text_input(key="full_self_pay_yuan").set_value("60")
    app.text_input(key="partial_first_self_pay_yuan").set_value("50")
    app.button(key="calculate").click().run(timeout=10)

    assert "两类自付合计不能超过医疗总费用" in "\n".join(
        item.value for item in app.error
    )
    assert "calculation_result" not in app.session_state


def test_download_bytes_open_as_three_sheet_workbook(
    calculation_db: Path,
) -> None:
    app = _run_calculation_page(calculation_db)
    app.button(key="calculate").click().run(timeout=10)

    workbook = load_workbook(BytesIO(app.session_state["excel_bytes"]))

    assert workbook.sheetnames == ["测算结果", "计算过程", "政策依据"]
    assert "课程演示" in workbook["测算结果"]["A1"].value
    download_buttons = app.get("download_button")
    assert len(download_buttons) == 1
    assert download_buttons[0].label == "下载 Excel 测算单"


def test_history_save_failure_keeps_current_result(
    calculation_db: Path,
) -> None:
    app = _run_calculation_page(
        calculation_db,
        fail_history_save=True,
    )
    app.button(key="calculate").click().run(timeout=10)

    warnings = "\n".join(item.value for item in app.warning)

    assert not app.exception
    assert "calculation_result" in app.session_state
    assert "历史记录未保存" in warnings
    assert "excel_bytes" in app.session_state


def test_unmatched_rule_does_not_fabricate_result(
    calculation_db: Path,
) -> None:
    app = _run_calculation_page(calculation_db)
    app.selectbox(key="insurance_type").select("城乡居民医保")
    app.button(key="calculate").click().run(timeout=10)

    warnings = "\n".join(item.value for item in app.warning)

    assert not app.exception
    assert "没有找到" in warnings
    assert "calculation_result" not in app.session_state
