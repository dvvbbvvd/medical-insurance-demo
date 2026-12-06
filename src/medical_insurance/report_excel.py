"""生成可离线下载和复核的四工作表报销测算单。"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.worksheet import Worksheet

from medical_insurance.models import (
    CalculationInput,
    CalculationResult,
    PolicyDocument,
    PolicyRule,
    ReimbursementRange,
    RoughReimbursementEstimate,
    RuleGap,
)

DISCLAIMER = (
    "课程演示：本表基于版本化政策规则和用户输入生成，仅用于课程展示，"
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
    sheet["A2"] = "本年度第几次住院"
    sheet["B2"] = data.hospitalization_sequence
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


def _write_range_result_sheet(
    sheet: Worksheet,
    data: CalculationInput,
    result: ReimbursementRange,
) -> None:
    _style_disclaimer(sheet)
    rows: list[tuple[str, int | float | str]] = [
        ("本年度第几次住院", data.hospitalization_sequence),
        ("结算日期", data.settlement_date.isoformat()),
        ("医疗总费用（元）", _yuan(data.total_cost_fen)),
        ("基金预计支付下限（元）", _yuan(result.fund_payment_min_fen)),
        ("基金预计支付上限（元）", _yuan(result.fund_payment_max_fen)),
        ("个人负担预计下限（元）", _yuan(result.personal_total_min_fen)),
        ("个人负担预计上限（元）", _yuan(result.personal_total_max_fen)),
        ("未定条件", "；".join(result.missing_conditions) or "无"),
        ("测算提示", "；".join(result.warnings) or "无"),
    ]
    for row_number, (label, value) in enumerate(rows, start=2):
        sheet.cell(row=row_number, column=1, value=label)
        cell = sheet.cell(row=row_number, column=2, value=value)
        if isinstance(value, float):
            cell.number_format = _MONEY_FORMAT

    _style_key_value_rows(sheet, len(rows) + 1)
    sheet.column_dimensions["A"].width = 30
    sheet.column_dimensions["B"].width = 52
    sheet.freeze_panes = "A3"


def _write_rough_result_sheet(
    sheet: Worksheet,
    data: CalculationInput,
    result: RoughReimbursementEstimate,
) -> None:
    _style_disclaimer(sheet)
    rows: list[tuple[str, int | float | str]] = [
        ("本年度第几次住院", data.hospitalization_sequence),
        ("结算日期", data.settlement_date.isoformat()),
        ("医疗总费用（元）", _yuan(data.total_cost_fen)),
        ("目录外全自费（元）", _yuan(data.full_self_pay_fen)),
        ("乙类先自付（元）", _yuan(data.partial_first_self_pay_fen)),
        ("政策范围内费用（元）", _yuan(result.policy_scope_fen)),
        ("基金支付粗估下限（元）", _yuan(result.fund_payment_min_fen)),
        ("基金支付粗估上限（元）", _yuan(result.fund_payment_max_fen)),
        ("个人负担粗估下限（元）", _yuan(result.personal_total_min_fen)),
        ("个人负担粗估上限（元）", _yuan(result.personal_total_max_fen)),
        ("结果类型", "课程演示粗估"),
        ("测算提示", "；".join(result.warnings)),
    ]
    for row_number, (label, value) in enumerate(rows, start=2):
        sheet.cell(row=row_number, column=1, value=label)
        cell = sheet.cell(row=row_number, column=2, value=value)
        if isinstance(value, float):
            cell.number_format = _MONEY_FORMAT

    _style_key_value_rows(sheet, len(rows) + 1)
    sheet.column_dimensions["A"].width = 30
    sheet.column_dimensions["B"].width = 52
    sheet.freeze_panes = "A3"


def _write_candidates_sheet(
    sheet: Worksheet,
    result: ReimbursementRange,
) -> None:
    _style_disclaimer(sheet)
    headers = (
        "规则 ID",
        "年龄下限",
        "年龄上限",
        "缴费档次",
        "退休批次",
        "医院子类型",
        "基金支付（元）",
        "个人负担（元）",
        "规则版本",
    )
    for column, header in enumerate(headers, start=1):
        cell = sheet.cell(row=3, column=column, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.border = _THIN_BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row_number, candidate in enumerate(result.candidate_results, start=4):
        values = (
            candidate.rule_id,
            candidate.rule.age_min if candidate.rule.age_min is not None else "不限",
            candidate.rule.age_max if candidate.rule.age_max is not None else "不限",
            candidate.rule.contribution_tier or "不限",
            candidate.rule.retirement_batch or "不限",
            candidate.rule.hospital_subtype or "不限",
            _yuan(candidate.result.basic_payment_fen),
            _yuan(candidate.result.personal_total_fen),
            candidate.rule.version,
        )
        for column, value in enumerate(values, start=1):
            cell = sheet.cell(row=row_number, column=column, value=value)
            cell.border = _THIN_BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if column in {7, 8}:
                cell.number_format = _MONEY_FORMAT

    widths = {
        "A": 34,
        "B": 12,
        "C": 12,
        "D": 18,
        "E": 18,
        "F": 20,
        "G": 18,
        "H": 18,
        "I": 16,
    }
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A4"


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


def _write_range_steps_sheet(
    sheet: Worksheet,
    result: ReimbursementRange,
) -> None:
    _style_disclaimer(sheet)
    headers = (
        "候选规则 ID",
        "步骤序号",
        "计算步骤",
        "输入参数",
        "公式",
        "输出（分）",
        "输出（元）",
        "证据规则 ID",
    )
    for column, header in enumerate(headers, start=1):
        cell = sheet.cell(row=3, column=column, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.border = _THIN_BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center")

    row_number = 4
    for candidate in result.candidate_results:
        for step_number, step in enumerate(candidate.result.steps, start=1):
            values = (
                candidate.rule_id,
                step_number,
                step.name,
                _input_values_text(step.input_values),
                step.formula,
                step.output_fen,
                _yuan(step.output_fen) if step.output_fen is not None else None,
                step.rule_id,
            )
            for column, value in enumerate(values, start=1):
                cell = sheet.cell(row=row_number, column=column, value=value)
                cell.border = _THIN_BORDER
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if column == 7 and value is not None:
                    cell.number_format = _MONEY_FORMAT
            row_number += 1

    widths = {
        "A": 34,
        "B": 10,
        "C": 18,
        "D": 42,
        "E": 34,
        "F": 16,
        "G": 16,
        "H": 28,
    }
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A4"


def _write_rough_steps_sheet(
    sheet: Worksheet,
    result: RoughReimbursementEstimate,
) -> None:
    _style_disclaimer(sheet)
    headers = ("步骤序号", "估算步骤", "公式", "结果（元）")
    for column, header in enumerate(headers, start=1):
        cell = sheet.cell(row=3, column=column, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.border = _THIN_BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center")

    rows: list[tuple[int, str, str, float]] = [
        (
            1,
            "计算政策范围内费用",
            "医疗总费用 - 目录外全自费 - 乙类先自付",
            _yuan(result.policy_scope_fen),
        ),
        (
            2,
            "基金支付粗估下限",
            "政策范围内费用 × 40%",
            _yuan(result.fund_payment_min_fen),
        ),
        (
            3,
            "基金支付粗估上限",
            "政策范围内费用 × 70%",
            _yuan(result.fund_payment_max_fen),
        ),
        (
            4,
            "个人负担粗估下限",
            "医疗总费用 - 基金支付粗估上限",
            _yuan(result.personal_total_min_fen),
        ),
        (
            5,
            "个人负担粗估上限",
            "医疗总费用 - 基金支付粗估下限",
            _yuan(result.personal_total_max_fen),
        ),
    ]
    for row_number, values in enumerate(rows, start=4):
        for column, value in enumerate(values, start=1):
            cell = sheet.cell(row=row_number, column=column, value=value)
            cell.border = _THIN_BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        sheet.cell(row=row_number, column=4).number_format = _MONEY_FORMAT

    widths = {"A": 12, "B": 24, "C": 44, "D": 18}
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A4"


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
        ("来源文档 ID", document.id, None),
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


def _write_range_policy_sheet(
    sheet: Worksheet,
    result: ReimbursementRange,
    documents: Mapping[str, PolicyDocument],
) -> None:
    _style_disclaimer(sheet)
    headers = (
        "候选规则 ID",
        "来源文档 ID",
        "政策标题",
        "政策文号",
        "规则有效期",
        "来源链接",
        "适用条件",
        "政策数据版本",
        "字段证据原文",
    )
    for column, header in enumerate(headers, start=1):
        cell = sheet.cell(row=3, column=column, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.border = _THIN_BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center")

    row_number = 4
    for candidate in result.candidate_results:
        document_ids = list(
            dict.fromkeys(
                document_id
                for document_id in (
                    candidate.rule.source_document_id,
                    *(
                        evidence.document_id
                        for evidence in candidate.rule.evidence
                    ),
                )
                if document_id
            )
        )
        if not document_ids:
            document_ids = [""]
        for document_id in document_ids:
            document = documents.get(document_id)
            evidence_text = "；".join(
                evidence.quoted_text
                for evidence in candidate.rule.evidence
                if evidence.document_id == document_id
            )
            values = (
                candidate.rule_id,
                document_id or "未关联",
                document.title if document is not None else "文档快照未提供",
                (
                    document.document_number or "未注明"
                    if document is not None
                    else "未提供"
                ),
                (
                    f"{candidate.rule.effective_from.isoformat()} 至 "
                    f"{candidate.rule.effective_to.isoformat()}"
                    if candidate.rule.effective_to is not None
                    else f"{candidate.rule.effective_from.isoformat()} 起"
                ),
                document.source_url or "未注明" if document is not None else "未提供",
                _condition_text(document) if document is not None else "未提供",
                document.version if document is not None else "未提供",
                evidence_text or "未提供",
            )
            for column, value in enumerate(values, start=1):
                cell = sheet.cell(row=row_number, column=column, value=value)
                cell.border = _THIN_BORDER
                cell.alignment = Alignment(vertical="top", wrap_text=True)
            row_number += 1

    widths = {
        "A": 34,
        "B": 24,
        "C": 36,
        "D": 22,
        "E": 28,
        "F": 48,
        "G": 34,
        "H": 18,
        "I": 56,
    }
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A4"


def _write_rough_policy_sheet(sheet: Worksheet) -> None:
    _style_disclaimer(sheet)
    rows = (
        ("结果类型", "课程演示粗估"),
        ("官方测算依据", "无官方可计算规则"),
        (
            "说明",
            "政策参数不足，40% 和 70% 为课程演示假设，不是官方政策比例。",
        ),
        ("使用边界", "不得将本表金额作为真实医保结算或报销依据。"),
    )
    for row_number, (label, value) in enumerate(rows, start=2):
        sheet.cell(row=row_number, column=1, value=label)
        sheet.cell(row=row_number, column=2, value=value)

    _style_key_value_rows(sheet, len(rows) + 1)
    sheet.column_dimensions["A"].width = 24
    sheet.column_dimensions["B"].width = 64
    sheet.freeze_panes = "A3"


def build_calculation_workbook(
    data: CalculationInput,
    result: (
        CalculationResult
        | ReimbursementRange
        | RoughReimbursementEstimate
    ),
    rule: PolicyRule | None = None,
    document: PolicyDocument | None = None,
    rule_gaps: Sequence[RuleGap] = (),
    documents: Mapping[str, PolicyDocument] | None = None,
) -> bytes:
    """在内存中生成精确、候选范围或课程粗估的复核工作簿。"""

    workbook = Workbook()
    result_sheet = workbook.active
    result_sheet.title = "测算结果"
    if isinstance(result, RoughReimbursementEstimate):
        steps_sheet = workbook.create_sheet("计算过程")
        policy_sheet = workbook.create_sheet("政策依据")
        gaps_sheet = workbook.create_sheet("规则缺口")
        _write_rough_result_sheet(result_sheet, data, result)
        _write_rough_steps_sheet(steps_sheet, result)
        _write_rough_policy_sheet(policy_sheet)
    elif isinstance(result, ReimbursementRange):
        candidates_sheet = workbook.create_sheet("候选范围")
        steps_sheet = workbook.create_sheet("计算过程")
        policy_sheet = workbook.create_sheet("政策依据")
        gaps_sheet = workbook.create_sheet("规则缺口")
        candidate_documents = dict(documents or {})
        if document is not None:
            candidate_documents.setdefault(document.id, document)
        _write_range_result_sheet(result_sheet, data, result)
        _write_candidates_sheet(candidates_sheet, result)
        _write_range_steps_sheet(steps_sheet, result)
        _write_range_policy_sheet(policy_sheet, result, candidate_documents)
    else:
        if rule is None or document is None:
            raise ValueError("单结果工作簿必须提供规则和政策文档")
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
