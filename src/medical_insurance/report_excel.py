"""生成可离线下载和复核的四工作表报销测算单。"""

from __future__ import annotations

import json
from collections.abc import Sequence
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.worksheet import Worksheet

from medical_insurance.models import (
    CalculationInput,
    CalculationResult,
    PolicyDocument,
    PolicyRule,
    RuleGap,
)

DISCLAIMER = (
    "课程演示：本表基于内置演示测算规则生成，仅用于课程展示，"
    "不构成真实医保经办或报销结论。"
)

_THIN_BORDER = Border(
    left=Side(style="thin", color="D9D9D9"),
    right=Side(style="thin", color="D9D9D9"),
    top=Side(style="thin", color="D9D9D9"),
    bottom=Side(style="thin", color="D9D9D9"),
)
_LABEL_FILL = PatternFill("solid", fgColor="EAF2F8")
_DISCLAIMER_FILL = PatternFill("solid", fgColor="FFF2CC")
_DISCLAIMER_FONT = Font(bold=True, color="9C0006")
_TITLE_FONT = Font(bold=True, color="1F4E78")
_MONEY_FORMAT = "0.00"


def _style_disclaimer(sheet: Worksheet) -> None:
    cell = sheet["A1"]
    cell.value = DISCLAIMER
    cell.font = _DISCLAIMER_FONT
    cell.fill = _DISCLAIMER_FILL
    cell.alignment = Alignment(wrap_text=True, vertical="center")
    sheet.row_dimensions[1].height = 36


def _style_key_value_rows(sheet: Worksheet, last_row: int) -> None:
    for row in range(2, last_row + 1):
        sheet.cell(row=row, column=1).font = Font(bold=True)
        sheet.cell(row=row, column=1).fill = _LABEL_FILL
        for column in (1, 2):
            cell = sheet.cell(row=row, column=column)
            cell.border = _THIN_BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)


def _yuan(fen: int) -> float:
    return fen / 100


def _write_result_sheet(
    sheet: Worksheet,
    data: CalculationInput,
    result: CalculationResult,
) -> None:
    _style_disclaimer(sheet)
    sheet["A3"] = "结算日期"
    sheet["B3"] = data.settlement_date.isoformat()
    rows: list[tuple[str, int | float | str, str | None]] = [
        ("医疗总费用（元）", _yuan(data.total_cost_fen), _MONEY_FORMAT),
        ("目录外全自费（元）", _yuan(data.full_self_pay_fen), _MONEY_FORMAT),
        (
            "乙类先自付（元）",
            _yuan(data.partial_first_self_pay_fen),
            _MONEY_FORMAT,
        ),
        ("政策范围内费用（元）", _yuan(result.policy_scope_fen), _MONEY_FORMAT),
        (
            "实际起付线（元）",
            _yuan(result.deductible_applied_fen),
            _MONEY_FORMAT,
        ),
        ("可支付基数（元）", _yuan(result.payable_base_fen), _MONEY_FORMAT),
        (
            "未封顶支付额（元）",
            _yuan(result.uncapped_payment_fen),
            _MONEY_FORMAT,
        ),
        ("限额截断金额（元）", _yuan(result.cap_limited_fen), _MONEY_FORMAT),
        ("基本医保支付（元）", _yuan(result.basic_payment_fen), _MONEY_FORMAT),
        ("个人分担比例部分（元）", _yuan(result.coinsurance_fen), _MONEY_FORMAT),
        ("个人负担合计（元）", _yuan(result.personal_total_fen), _MONEY_FORMAT),
    ]
    for row_number, (label, value, number_format) in enumerate(rows, start=4):
        sheet.cell(row=row_number, column=1, value=label)
        cell = sheet.cell(row=row_number, column=2, value=value)
        if number_format is not None:
            cell.number_format = number_format

    last_data_row = 3 + len(rows)
    if result.warnings:
        warning_row = last_data_row + 2
        sheet.cell(row=warning_row, column=1, value="测算提示")
        sheet.cell(
            row=warning_row,
            column=2,
            value="；".join(result.warnings),
        )
        _style_key_value_rows(sheet, warning_row)
    else:
        _style_key_value_rows(sheet, last_data_row)

    sheet.column_dimensions["A"].width = 30
    sheet.column_dimensions["B"].width = 46
    sheet.freeze_panes = "A3"


def _input_values_text(input_values: dict[str, int | str]) -> str:
    return json.dumps(input_values, ensure_ascii=False, sort_keys=True)


def _write_steps_sheet(sheet: Worksheet, result: CalculationResult) -> None:
    _style_disclaimer(sheet)
    for row_number, step in enumerate(result.steps, start=2):
        values = [
            row_number - 1,
            step.name,
            _input_values_text(step.input_values),
            step.formula,
            step.output_fen,
            _yuan(step.output_fen) if step.output_fen is not None else None,
            step.rule_id,
        ]
        for column, value in enumerate(values, start=1):
            cell = sheet.cell(row=row_number, column=column, value=value)
            cell.border = _THIN_BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        if sheet.cell(row=row_number, column=6).value is not None:
            sheet.cell(row=row_number, column=6).number_format = _MONEY_FORMAT

    widths = {"A": 8, "B": 18, "C": 42, "D": 34, "E": 16, "F": 16, "G": 28}
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "B2"


def _condition_text(document: PolicyDocument) -> str:
    interpretation = document.interpretation
    if interpretation is None or not interpretation.applicable_conditions:
        return "政策原文未说明"
    return "；".join(
        point.text for point in interpretation.applicable_conditions
    )


def _write_policy_sheet(
    sheet: Worksheet,
    rule: PolicyRule,
    document: PolicyDocument,
) -> None:
    _style_disclaimer(sheet)
    payment_rate: int | float | str = (
        float(rule.reimbursement_rate)
        if rule.reimbursement_rate is not None
        else "按支付段计算（见“计算过程”）"
    )
    rows: list[tuple[str, int | float | str | None, str | None]] = [
        ("来源文档 ID", rule.source_document_id, None),
        ("规则 ID", rule.id, None),
        ("政策标题", document.title, None),
        ("政策文号", document.document_number or "未注明", None),
        (
            "政策生效日期",
            document.effective_from.isoformat()
            if document.effective_from is not None
            else "生效日期待核验",
            None,
        ),
        (
            "规则生效日期",
            rule.effective_from.isoformat(),
            None,
        ),
        (
            "规则失效日期",
            rule.effective_to.isoformat() if rule.effective_to else "未注明",
            None,
        ),
        ("来源链接", document.source_url or "未注明", None),
        ("适用条件", _condition_text(document), None),
        ("起付线（元）", _yuan(rule.deductible_fen), _MONEY_FORMAT),
        (
            "支付比例",
            payment_rate,
            "0.00%" if isinstance(payment_rate, int | float) else None,
        ),
        (
            "年度限额（元）",
            _yuan(rule.annual_cap_fen) if rule.annual_cap_fen is not None else "未配置",
            _MONEY_FORMAT,
        ),
        ("演示规则版本", rule.version, None),
        ("政策数据版本", document.version, None),
    ]
    for row_number, (label, value, number_format) in enumerate(rows, start=2):
        sheet.cell(row=row_number, column=1, value=label)
        cell = sheet.cell(row=row_number, column=2, value=value)
        if number_format is not None and isinstance(value, int | float):
            cell.number_format = number_format

    _style_key_value_rows(sheet, len(rows) + 1)
    sheet.column_dimensions["A"].width = 24
    sheet.column_dimensions["B"].width = 58
    sheet.freeze_panes = "A3"


def _write_gaps_sheet(
    sheet: Worksheet,
    rule_gaps: Sequence[RuleGap],
) -> None:
    _style_disclaimer(sheet)
    if not rule_gaps:
        sheet["A3"] = "无规则缺口"
        sheet["A3"].font = Font(bold=True)
        return

    headers = (
        "地区代码",
        "缺失字段",
        "缺失条件",
        "关联政策文档",
        "说明",
    )
    for column, header in enumerate(headers, start=1):
        cell = sheet.cell(row=3, column=column, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.border = _THIN_BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row_number, gap in enumerate(rule_gaps, start=4):
        values = (
            gap.region_code,
            "；".join(gap.missing_fields) or "—",
            "；".join(gap.missing_conditions) or "—",
            "；".join(gap.policy_document_ids) or "—",
            gap.explanation,
        )
        for column, value in enumerate(values, start=1):
            cell = sheet.cell(row=row_number, column=column, value=value)
            cell.border = _THIN_BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)

    widths = {"A": 14, "B": 28, "C": 32, "D": 28, "E": 58}
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A4"


def build_calculation_workbook(
    data: CalculationInput,
    result: CalculationResult,
    rule: PolicyRule,
    document: PolicyDocument,
    rule_gaps: Sequence[RuleGap] = (),
) -> bytes:
    """在内存中生成包含规则缺口说明的可复核 xlsx。"""

    workbook = Workbook()
    result_sheet = workbook.active
    result_sheet.title = "测算结果"
    steps_sheet = workbook.create_sheet("计算过程")
    policy_sheet = workbook.create_sheet("政策依据")
    gaps_sheet = workbook.create_sheet("规则缺口")

    _write_result_sheet(result_sheet, data, result)
    _write_steps_sheet(steps_sheet, result)
    _write_policy_sheet(policy_sheet, rule, document)
    _write_gaps_sheet(gaps_sheet, rule_gaps)

    workbook.properties.title = "异地就医医保报销测算单"
    workbook.properties.creator = "异地就医医保政策解读、检索与报销测算系统"
    workbook.properties.description = DISCLAIMER
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
