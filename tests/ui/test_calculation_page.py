from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import load_workbook
from pydantic import TypeAdapter
from streamlit.testing.v1 import AppTest

import medical_insurance.history as history_module
import medical_insurance.ui.runtime as runtime
from medical_insurance.history import HistoryRepository
from medical_insurance.models import (
    CalculationResult,
    PolicyDocument,
    PolicyRule,
    ReimbursementRange,
    RoughReimbursementEstimate,
    RuleGap,
)
from medical_insurance.policy_loader import load_policy_package
from medical_insurance.policy_repository import PolicyRepository
from medical_insurance.ui.charts import build_cost_breakdown_chart
from medical_insurance.ui.formatting import parse_yuan_to_fen

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CALCULATION_PAGE = PROJECT_ROOT / "pages" / "2_报销测算.py"
ORIGINAL_DB_PATH = runtime.DEFAULT_DB_PATH
ORIGINAL_HISTORY_SAVE = HistoryRepository.save
ORIGINAL_CREATE_HISTORY_REPOSITORY = history_module.create_history_repository


@pytest.fixture(autouse=True)
def _restore_test_globals() -> None:
    runtime.DEFAULT_DB_PATH = ORIGINAL_DB_PATH
    HistoryRepository.save = ORIGINAL_HISTORY_SAVE
    history_module.create_history_repository = ORIGINAL_CREATE_HISTORY_REPOSITORY
    yield
    runtime.DEFAULT_DB_PATH = ORIGINAL_DB_PATH
    HistoryRepository.save = ORIGINAL_HISTORY_SAVE
    history_module.create_history_repository = ORIGINAL_CREATE_HISTORY_REPOSITORY


@pytest.fixture
def calculation_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "calculation-page.db"
    package = load_policy_package(
        PROJECT_ROOT / "data" / "policies",
        PROJECT_ROOT / "data" / "rules",
    )
    fixture_document = PolicyDocument.model_validate_json(
        (
            PROJECT_ROOT
            / "tests"
            / "fixtures"
            / "policy_package"
            / "policies"
            / "filing.json"
        ).read_text(encoding="utf-8")
    )
    fixture_rules = TypeAdapter(list[PolicyRule]).validate_json(
        (
            PROJECT_ROOT
            / "tests"
            / "fixtures"
            / "policy_package"
            / "rules"
            / "valid.json"
        ).read_text(encoding="utf-8")
    )
    package = package.model_copy(
        update={
            "documents": [
                *[
                    document
                    for document in package.documents
                    if document.region_code != "120000"
                ],
                fixture_document,
            ],
            "rules": [
                *[
                    rule
                    for rule in package.rules
                    if rule.region_code != "120000"
                ],
                *fixture_rules,
            ],
            "rule_gaps": [
                *[
                    gap
                    for gap in package.rule_gaps
                    if gap.region_code not in {"120000", "320100"}
                ],
                RuleGap(
                    region_code="320100",
                    policy_document_ids=[],
                    missing_fields=["payment_tiers[0].rate"],
                    missing_conditions=[],
                    explanation=(
                        "南京市的完整支付比例尚未核实，"
                        "当前只能检索政策，不能生成报销金额。"
                    ),
                ),
            ]
        }
    )
    PolicyRepository(db_path).import_package(package)
    return db_path


@pytest.fixture
def app(calculation_db: Path) -> AppTest:
    return _run_calculation_page(calculation_db)


def _run_calculation_page(
    db_path: Path,
    *,
    fail_history_save: bool = False,
) -> AppTest:
    save_patch = ""
    if fail_history_save:
        save_patch = """
import medical_insurance.history as history_module

class FailingHistoryRepository:
    def save(self, *args, **kwargs):
        raise sqlite3.OperationalError("模拟历史存储失败")

history_module.create_history_repository = (
    lambda *args, **kwargs: FailingHistoryRepository()
)
"""
    source = f"""
from pathlib import Path
import runpy
import sqlite3

import medical_insurance.ui.runtime as runtime

runtime.DEFAULT_DB_PATH = Path({str(db_path)!r})
{save_patch}
runpy.run_path({str(CALCULATION_PAGE)!r}, run_name="__main__")
"""
    return AppTest.from_string(source).run(timeout=10)


def _fill_guangzhou_cross_province_case(app: AppTest) -> None:
    app.selectbox(key="insured_region_code").select("440100（广州市）")
    app.selectbox(key="treatment_region_code").select("110000（北京市）")
    app.selectbox(key="filing_type").select("转诊转院备案")
    app.selectbox(key="hospital_level").select("三级医院")
    app.date_input(key="settlement_date").set_value("2026-12-05")


def _fill_shanghai_age_range_case(app: AppTest) -> None:
    app.selectbox(key="insured_region_code").select("310000（上海市）")
    app.selectbox(key="treatment_region_code").select("110000（北京市）")
    app.selectbox(key="insurance_type").select("城乡居民医保")
    app.selectbox(key="filing_type").select("长期居住备案")
    app.selectbox(key="hospital_level").select("三级医院")
    app.date_input(key="settlement_date").set_value("2026-12-05")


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


def _assert_rough_result_is_visible_and_saved(app: AppTest) -> None:
    visible_text = "\n".join(
        block.value
        for block in [
            *app.markdown,
            *app.warning,
            *app.info,
        ]
    )
    outcome = app.session_state["calculation_outcome"]
    rough_result = app.session_state["calculation_rough"]
    history = app.session_state["medical_insurance_history"]

    assert isinstance(outcome, RoughReimbursementEstimate)
    assert outcome == rough_result
    assert "课程演示粗估" in visible_text
    assert "¥4,080.00 – ¥7,140.00" in visible_text
    assert "¥4,860.00 – ¥7,920.00" in visible_text
    assert "40%" in visible_text
    assert "70%" in visible_text
    assert len(app.get("download_button")) == 1
    assert history[0].result == outcome
    assert history[0].rule_snapshot is None
    assert history[0].document_snapshot is None
    assert app.session_state["history_record_id"] == 1
    assert app.session_state["history_save_error"] is None


def test_condition_insufficient_shows_rough_result_and_missing_field(
    app: AppTest,
) -> None:
    app.selectbox(key="insured_region_code").select("320100（南京市）")
    app.date_input(key="settlement_date").set_value("2026-12-05")
    app.button(key="calculate").click().run(timeout=10)

    assert "条件不足" in app.warning[0].value
    visible_text = "\n".join(
        block.value
        for block in [
            *app.markdown,
            *app.warning,
        ]
    )
    assert "payment_tiers[0].rate" in visible_text
    assert "基本医保基金估算支付" not in visible_text
    assert "calculation_result" not in app.session_state
    _assert_rough_result_is_visible_and_saved(app)


def test_public_history_notice_is_visible(app: AppTest) -> None:
    info_text = "\n".join(block.value for block in app.info)

    assert "刷新后可能丢失" in info_text


def test_resident_insurance_refreshes_person_category_options(
    app: AppTest,
) -> None:
    app.selectbox(key="insurance_type").select("城乡居民医保")
    app.run(timeout=10)

    person_options = app.selectbox(key="person_category").options

    assert person_options == ["成年居民", "在校学生", "儿童"]


def test_matching_rule_shows_calculable_cited_result(app: AppTest) -> None:
    _fill_guangzhou_cross_province_case(app)
    app.button(key="calculate").click().run(timeout=10)

    markdown_text = "\n".join(item.value for item in app.markdown)
    dataframes = "\n".join(
        item.value.to_string() for item in app.dataframe
    )

    assert not app.exception
    assert "可计算" in "\n".join(item.value for item in app.success)
    result = app.session_state["calculation_result"]
    assert result.basic_payment_fen >= 0
    assert "guangzhou-referral-tertiary-fixture" in markdown_text
    assert "广东省跨省异地就医直接结算测试政策" in markdown_text
    assert "测试夹具〔2026〕1号" in markdown_text
    assert "payment-rates" in markdown_text
    assert "支付比例为80%" in markdown_text
    assert (
        "https://example.gov.cn/guangdong-cross-province-fixture"
        in markdown_text
    )
    assert "80.00%" in dataframes
    assert "-10.00 个百分点" in dataframes
    assert "70.00%" in dataframes
    assert "75.00%" in dataframes
    assert "个人负担合计" in markdown_text
    assert "政策依据" in markdown_text
    assert "政策范围内费用" in dataframes
    assert "比例计算" in dataframes
    assert len(app.get("plotly_chart")) == 1
    assert app.button(key="view_policy_source").label == "查看相关政策原文"
    history = app.session_state["medical_insurance_history"]
    assert len(history) == 1
    assert history[0].rule_snapshot.id == "guangzhou-referral-tertiary-fixture"


def test_range_estimated_shows_fund_and_personal_ranges(app: AppTest) -> None:
    _fill_shanghai_age_range_case(app)
    app.button(key="calculate").click().run(timeout=10)

    markdown_text = "\n".join(item.value for item in app.markdown)
    range_result = app.session_state["calculation_range"]

    assert isinstance(range_result, ReimbursementRange)
    assert "基金预计支付" in markdown_text
    assert "–" in markdown_text
    assert "个人负担预计" in markdown_text
    assert "基本医保基金估算支付" not in markdown_text


def test_range_result_exports_workbook_and_saves_history(app: AppTest) -> None:
    _fill_shanghai_age_range_case(app)
    app.button(key="calculate").click().run(timeout=10)

    history = app.session_state["medical_insurance_history"]
    assert isinstance(history[0].result, ReimbursementRange)
    assert app.session_state["history_record_id"] == 1
    assert app.session_state["history_save_error"] is None
    assert len(app.get("download_button")) == 1


def test_range_lists_candidate_rules_and_missing_condition(
    app: AppTest,
) -> None:
    _fill_shanghai_age_range_case(app)
    app.button(key="calculate").click().run(timeout=10)

    markdown_text = "\n".join(item.value for item in app.markdown)

    assert "shanghai-resident-adult-under60-tertiary-cross-province" in markdown_text
    assert "shanghai-resident-adult-60plus-tertiary-cross-province" in markdown_text
    assert "年龄" in markdown_text
    assert "上海市城乡居民基本医疗保险办法" in markdown_text


def test_optional_age_selects_exact_candidate_rule(app: AppTest) -> None:
    _fill_shanghai_age_range_case(app)
    app.text_input(key="age").set_value("65")
    app.button(key="calculate").click().run(timeout=10)

    assert app.session_state["calculation_data"].age == 65
    assert (
        app.session_state["calculation_rule"].id
        == "shanghai-resident-adult-60plus-tertiary-cross-province"
    )


def test_calculation_regions_come_from_region_catalog(app: AppTest) -> None:
    insured_options = app.selectbox(key="insured_region_code").options
    treatment_options = app.selectbox(key="treatment_region_code").options

    assert not app.exception
    assert "320100（南京市）" in insured_options
    assert "110000（北京市）" in insured_options
    assert "440100（广州市）" in insured_options
    assert treatment_options == insured_options
    assert not any("DEMO-" in option for option in insured_options)


def test_negative_amount_clears_previous_result(app: AppTest) -> None:
    _fill_guangzhou_cross_province_case(app)
    app.button(key="calculate").click().run(timeout=10)
    assert "calculation_result" in app.session_state

    app.text_input(key="total_cost_yuan").set_value("-1")
    app.button(key="calculate").click().run(timeout=10)

    assert "金额不能为负" in "\n".join(item.value for item in app.error)
    assert "calculation_result" not in app.session_state


def test_hospitalization_sequence_is_captured_in_result_and_export(
    app: AppTest,
) -> None:
    _fill_guangzhou_cross_province_case(app)
    app.number_input(key="hospitalization_sequence").set_value(2)
    app.button(key="calculate").click().run(timeout=10)

    data = app.session_state["calculation_data"]
    workbook = load_workbook(BytesIO(app.session_state["excel_bytes"]))

    assert data.hospitalization_sequence == 2
    assert workbook["测算结果"]["B2"].value == 2


@pytest.mark.parametrize(
    ("field_key", "value", "message"),
    [
        ("total_cost_yuan", "12.345", "金额最多保留两位小数"),
        ("total_cost_yuan", "", "金额不能为空"),
    ],
)
def test_invalid_amount_format_does_not_calculate(
    app: AppTest,
    field_key: str,
    value: str,
    message: str,
) -> None:
    _fill_guangzhou_cross_province_case(app)
    app.text_input(key=field_key).set_value(value)
    app.button(key="calculate").click().run(timeout=10)

    assert message in "\n".join(item.value for item in app.error)
    assert "calculation_result" not in app.session_state


def test_self_pay_total_above_total_cost_is_rejected(
    app: AppTest,
) -> None:
    _fill_guangzhou_cross_province_case(app)
    app.text_input(key="total_cost_yuan").set_value("100")
    app.text_input(key="full_self_pay_yuan").set_value("60")
    app.text_input(key="partial_first_self_pay_yuan").set_value("50")
    app.button(key="calculate").click().run(timeout=10)

    assert "两类自付合计不能超过医疗总费用" in "\n".join(
        item.value for item in app.error
    )
    assert "calculation_result" not in app.session_state


def test_download_bytes_open_as_four_sheet_workbook(app: AppTest) -> None:
    _fill_guangzhou_cross_province_case(app)
    app.button(key="calculate").click().run(timeout=10)

    workbook = load_workbook(BytesIO(app.session_state["excel_bytes"]))

    assert workbook.sheetnames == [
        "测算结果",
        "计算过程",
        "政策依据",
        "规则缺口",
    ]
    assert "课程演示" in workbook["测算结果"]["A1"].value
    gap_values = [
        cell.value
        for row in workbook["规则缺口"].iter_rows()
        for cell in row
    ]
    assert "payment_tiers[0].rate" in gap_values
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
    _fill_guangzhou_cross_province_case(app)
    app.button(key="calculate").click().run(timeout=10)

    warnings = "\n".join(item.value for item in app.warning)

    assert not app.exception
    assert "calculation_result" in app.session_state
    assert "历史记录未保存" in warnings
    assert "excel_bytes" in app.session_state


def test_policy_gap_region_is_labeled_and_shows_rough_result(
    app: AppTest,
) -> None:
    app.selectbox(key="insured_region_code").select("110000（北京市）")
    app.selectbox(key="treatment_region_code").select("110000（北京市）")
    app.button(key="calculate").click().run(timeout=10)

    warning_text = "\n".join(item.value for item in app.warning)
    visible_text = "\n".join(
        block.value
        for block in [
            *app.markdown,
            *app.warning,
        ]
    )

    assert not app.exception
    assert "条件不足" in warning_text
    assert "deductible_fen" in visible_text
    assert "payment_tiers" in visible_text
    assert "annual_limit_fen" in visible_text
    assert "基本医保基金估算支付" not in visible_text
    assert "calculation_result" not in app.session_state
    _assert_rough_result_is_visible_and_saved(app)


def test_region_without_policy_or_rule_is_labeled_and_shows_rough_result(
    app: AppTest,
) -> None:
    app.selectbox(key="insured_region_code").select("120000（天津市）")
    app.selectbox(key="treatment_region_code").select("110000（北京市）")
    app.button(key="calculate").click().run(timeout=10)

    warnings = "\n".join(item.value for item in app.warning)

    assert not app.exception
    assert "暂无规则" in warnings
    assert "calculation_result" not in app.session_state
    _assert_rough_result_is_visible_and_saved(app)


def test_expired_rule_is_labeled_and_shows_rough_result(app: AppTest) -> None:
    _fill_guangzhou_cross_province_case(app)
    app.date_input(key="settlement_date").set_value("2027-01-01")
    app.button(key="calculate").click().run(timeout=10)

    warnings = "\n".join(item.value for item in app.warning)

    assert not app.exception
    assert "规则已失效" in warnings
    assert "失效日期" in warnings
    assert "calculation_result" not in app.session_state
    _assert_rough_result_is_visible_and_saved(app)
