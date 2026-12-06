from io import BytesIO

from openpyxl import load_workbook

from medical_insurance.calculator import (
    calculate_reimbursement_range,
    calculate_rough_reimbursement_range,
)
from medical_insurance.report_excel import build_calculation_workbook


def test_workbook_contains_required_sheets_and_disclaimer(
    make_result_bundle,
    make_gap,
) -> None:
    data, result, rule, document = make_result_bundle()
    gap = make_gap(region_code="440100")
    content = build_calculation_workbook(
        data,
        result,
        rule,
        document,
        rule_gaps=[gap],
    )
    workbook = load_workbook(BytesIO(content))

    assert workbook.sheetnames == [
        "测算结果",
        "计算过程",
        "政策依据",
        "规则缺口",
    ]
    disclaimer = workbook["测算结果"]["A1"].value
    assert "课程演示" in disclaimer
    assert "版本化政策规则" in disclaimer
    assert "内置演示测算规则" not in disclaimer
    exported_steps = [
        row[1].value for row in workbook["计算过程"].iter_rows(min_row=2)
    ]
    assert exported_steps == [step.name for step in result.steps]
    assert workbook["政策依据"]["B2"].value == rule.source_document_id
    gap_values = [
        cell.value
        for row in workbook["规则缺口"].iter_rows()
        for cell in row
    ]
    assert "440100" in gap_values
    assert "deductible_fen" in gap_values
    assert "政策正文尚未公布该项完整计算参数。" in gap_values


def test_yuan_amounts_use_two_decimal_number_format(make_result_bundle) -> None:
    data, result, rule, document = make_result_bundle()
    workbook = load_workbook(
        BytesIO(build_calculation_workbook(data, result, rule, document))
    )
    sheet = workbook["测算结果"]

    assert sheet["A4"].value == "医疗总费用（元）"
    assert sheet["B4"].value == data.total_cost_fen / 100
    assert sheet["B4"].number_format == "0.00"
    assert sheet["A12"].value == "基本医保支付（元）"
    assert sheet["B12"].value == result.basic_payment_fen / 100
    assert sheet["A2"].value == "本年度第几次住院"
    assert sheet["B2"].value == data.hospitalization_sequence


def test_exported_steps_preserve_formula_and_trace(make_result_bundle) -> None:
    data, result, rule, document = make_result_bundle()
    workbook = load_workbook(
        BytesIO(build_calculation_workbook(data, result, rule, document))
    )
    sheet = workbook["计算过程"]

    first = result.steps[0]
    assert sheet["B2"].value == first.name
    assert sheet["D2"].value == first.formula
    assert sheet["E2"].value == first.output_fen
    assert sheet["G2"].value == first.rule_id


def test_range_workbook_contains_candidate_sheet_after_summary(
    make_input,
    make_rule,
    make_document,
) -> None:
    data = make_input()
    high = make_rule(id="range-high", reimbursement_rate="0.90")
    low = make_rule(id="range-low", reimbursement_rate="0.60")
    document = make_document()
    result = calculate_reimbursement_range(
        data,
        [high, low],
        {"demo-filing": document},
        missing_conditions=["缴费档次"],
    )

    workbook = load_workbook(
        BytesIO(
            build_calculation_workbook(
                data,
                result,
                rule=high,
                document=document,
                documents={"demo-filing": document},
            )
        )
    )

    assert workbook.sheetnames == [
        "测算结果",
        "候选范围",
        "计算过程",
        "政策依据",
        "规则缺口",
    ]
    candidate_values = [
        cell.value
        for row in workbook["候选范围"].iter_rows()
        for cell in row
    ]
    assert "range-high" in candidate_values
    assert "range-low" in candidate_values
    assert 315.0 in candidate_values
    assert 210.0 in candidate_values


def test_policy_sheet_contains_source_and_conditions(make_result_bundle) -> None:
    data, result, rule, document = make_result_bundle()
    workbook = load_workbook(
        BytesIO(build_calculation_workbook(data, result, rule, document))
    )
    sheet = workbook["政策依据"]
    values = [sheet.cell(row=row, column=2).value for row in range(1, 15)]

    assert document.title in values
    assert document.document_number in values
    assert document.source_url in values
    assert "异地长期居住人员适用。" in values
    assert rule.version in values
    assert "课程演示" in sheet["A1"].value


def test_policy_sheet_uses_loaded_document_for_canonical_rule(
    make_result_bundle,
) -> None:
    data, result, rule, document = make_result_bundle()
    canonical_rule = rule.model_copy(
        update={"source_document_id": "", "source_anchor": ""}
    )

    workbook = load_workbook(
        BytesIO(
            build_calculation_workbook(
                data,
                result,
                canonical_rule,
                document,
            )
        )
    )

    assert workbook["政策依据"]["B2"].value == document.id


def test_policy_sheet_marks_pending_effective_date(
    make_result_bundle,
) -> None:
    data, result, rule, document = make_result_bundle()
    pending_document = document.model_copy(
        update={
            "effective_date_status": "pending_verification",
            "effective_from": None,
            "effective_to": None,
        }
    )

    workbook = load_workbook(
        BytesIO(
            build_calculation_workbook(
                data,
                result,
                rule,
                pending_document,
            )
        )
    )

    assert workbook["政策依据"]["B6"].value == "生效日期待核验"


def test_rough_workbook_labels_formula_range_without_inventing_policy(
    make_input,
) -> None:
    data = make_input(
        total_cost_fen=1_200_000,
        full_self_pay_fen=120_000,
        partial_first_self_pay_fen=60_000,
    )
    result = calculate_rough_reimbursement_range(data)

    workbook = load_workbook(
        BytesIO(
            build_calculation_workbook(
                data,
                result,
                rule=None,
                document=None,
            )
        )
    )

    assert workbook.sheetnames == [
        "测算结果",
        "计算过程",
        "政策依据",
        "规则缺口",
    ]
    result_values = [
        cell.value
        for row in workbook["测算结果"].iter_rows()
        for cell in row
    ]
    step_values = [
        cell.value
        for row in workbook["计算过程"].iter_rows()
        for cell in row
    ]
    policy_values = [
        cell.value
        for row in workbook["政策依据"].iter_rows()
        for cell in row
    ]
    assert "课程演示粗估" in result_values
    assert 4_080.0 in result_values
    assert 7_140.0 in result_values
    assert 4_860.0 in result_values
    assert 7_920.0 in result_values
    assert "政策范围内费用 × 40%" in step_values
    assert "政策范围内费用 × 70%" in step_values
    assert "无官方可计算规则" in policy_values
