"""异地就医医保报销测算、证据展示、Excel 导出与匿名历史保存页面。"""

# Streamlit 从项目根目录执行页面脚本，因此先补充 src 搜索路径再导入业务模块。
# ruff: noqa: E402

from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import pandas as pd
import streamlit as st
from pydantic import ValidationError

import medical_insurance.history as history_module
import medical_insurance.ui.runtime as runtime_module
from medical_insurance.calculator import (
    calculate_reimbursement,
    calculate_reimbursement_range,
    calculate_rough_reimbursement_range,
)
from medical_insurance.config import DEFAULT_POLICIES_DIR, DEMO_DISCLAIMER
from medical_insurance.models import (
    CalculationInput,
    CalculationResult,
    FilingType,
    HospitalLevel,
    InsuranceType,
    PersonCategory,
    PolicyDocument,
    PolicyRule,
    Region,
    RegionLevel,
    ReimbursementRange,
    RoughReimbursementEstimate,
    SearchUnit,
)
from medical_insurance.regions import RegionCatalog
from medical_insurance.report_excel import build_calculation_workbook
from medical_insurance.rules import RuleMatch, RuleMatchStatus, match_policy_rule
from medical_insurance.ui.charts import build_cost_breakdown_chart
from medical_insurance.ui.formatting import format_fen, parse_yuan_to_fen
from medical_insurance.ui.runtime import RuntimeUnavailable, get_runtime

INSURANCE_LABELS = {
    "在职职工医保": InsuranceType.employee,
    "城乡居民医保": InsuranceType.resident,
}
PERSON_LABELS = {
    InsuranceType.employee: {
        "在职职工": PersonCategory.active_employee,
        "退休职工": PersonCategory.retired_employee,
    },
    InsuranceType.resident: {
        "成年居民": PersonCategory.resident_adult,
        "在校学生": PersonCategory.resident_student,
        "儿童": PersonCategory.resident_child,
    },
}
FILING_LABELS = {
    "长期居住备案": FilingType.long_term,
    "转诊转院备案": FilingType.referral,
    "异地急诊备案": FilingType.emergency,
    "未备案": FilingType.none,
}
HOSPITAL_LABELS = {
    "一级医院": HospitalLevel.primary,
    "二级医院": HospitalLevel.secondary,
    "三级医院": HospitalLevel.tertiary,
}
NO_OPTIONAL_CONDITION = "未选择，按政策生成范围"
RESULT_STATE_KEYS = (
    "calculation_data",
    "calculation_outcome",
    "calculation_result",
    "calculation_range",
    "calculation_rough",
    "calculation_rules",
    "calculation_rule",
    "calculation_document",
    "excel_bytes",
    "history_record_id",
    "history_save_error",
)


def _clear_result() -> None:
    for key in RESULT_STATE_KEYS:
        st.session_state.pop(key, None)


def _store_rough_result(
    data: CalculationInput,
    gaps,
) -> RoughReimbursementEstimate:
    result = calculate_rough_reimbursement_range(data)
    st.session_state["calculation_data"] = data
    st.session_state["calculation_outcome"] = result
    st.session_state["calculation_rough"] = result
    st.session_state["excel_bytes"] = build_calculation_workbook(
        data,
        result,
        rule_gaps=gaps,
    )
    try:
        history = history_module.create_history_repository(
            "default",
            runtime_module.DEFAULT_DB_PATH,
            st.session_state,
        )
        record_id = history.save(data, result)
    except Exception as exc:
        st.session_state["history_save_error"] = str(exc)
        st.session_state["history_record_id"] = None
    else:
        st.session_state["history_save_error"] = None
        st.session_state["history_record_id"] = record_id
    return result


def _region_label_for_code(
    code: str,
    labels: list[str],
    fallback: str,
) -> str:
    for label in labels:
        if label.startswith(f"{code}（"):
            return label
    return fallback


def _selectable_regions(catalog: RegionCatalog) -> list[Region]:
    """展示城市，并保留没有下级城市的直辖市。"""

    province_codes_with_cities = {
        region.parent_code
        for region in catalog.all()
        if region.level is RegionLevel.city
    }
    return [
        region
        for region in catalog.all()
        if region.level is RegionLevel.city
        or (
            region.level is RegionLevel.province
            and region.code not in province_codes_with_cities
        )
    ]


def _has_searchable_policy(
    region_code: str,
    units: list[SearchUnit],
    catalog: RegionCatalog,
) -> bool:
    search_codes = catalog.search_codes(region_code) | {"000000"}
    return any(
        not search_codes.isdisjoint(unit.region_codes)
        for unit in units
    )


def _first_error(exc: ValidationError) -> str:
    errors = exc.errors()
    if errors:
        return str(errors[0]["msg"]).removeprefix("Value error, ")
    return "输入数据不符合测算规则"


def _format_rate(rate: Decimal) -> str:
    return f"{rate * Decimal('100'):.2f}%"


def _format_points(points: Decimal) -> str:
    return f"{points:+.2f} 个百分点"


def _optional_rule_values(rules: list[PolicyRule], field_name: str) -> list[str]:
    return sorted(
        {
            value
            for rule in rules
            if (value := getattr(rule, field_name)) is not None
        }
    )


def _parse_optional_age(age_text: str) -> int | None:
    if not age_text.strip():
        return None
    try:
        age = int(age_text)
    except ValueError as exc:
        raise ValueError("年龄必须是 0 至 150 之间的整数") from exc
    if age < 0 or age > 150:
        raise ValueError("年龄必须是 0 至 150 之间的整数")
    return age


def _selected_optional_value(label: str) -> str | None:
    return None if label == NO_OPTIONAL_CONDITION else label


def _documents_for_rules(
    rules: list[PolicyRule],
    repository,
) -> dict[str, PolicyDocument]:
    document_ids = {
        document_id
        for rule in rules
        for document_id in (
            rule.source_document_id,
            *(evidence.document_id for evidence in rule.evidence),
        )
        if document_id
    }
    documents = {
        document_id: document
        for document_id in document_ids
        if (document := repository.get_document(document_id)) is not None
    }
    missing_ids = document_ids - documents.keys()
    if missing_ids:
        raise ValueError(
            "候选规则引用政策文档缺失："
            + "、".join(sorted(missing_ids))
        )
    return documents


def _render_policy_basis(
    rule: PolicyRule,
    document: PolicyDocument,
) -> None:
    st.markdown(
        f"""
**规则 ID：** `{rule.id}`

**政策标题：** {document.title}

**政策文号：** {document.document_number or "未注明"}

**来源链接：** {document.source_url or "未注明"}

**规则有效期：** {rule.effective_from.isoformat()} 至
{rule.effective_to.isoformat() if rule.effective_to else "未注明"}
"""
    )
    if rule.evidence:
        for evidence in rule.evidence:
            with st.container(border=True):
                st.markdown(
                    f"""
#### 证据 `{evidence.evidence_id}`

- 来源段落：`{evidence.anchor}`
- 原文引文：{evidence.quoted_text}
- 支持字段：{"、".join(f"`{field}`" for field in evidence.supports)}
- 映射说明：{evidence.derivation}
- 核验人：{evidence.checked_by}
- 核验日期：{evidence.checked_at.isoformat()}
"""
                )
    else:
        st.warning("该规则未提供字段级证据，请仅将结果用于课程流程展示。")


def _render_result_actions(
    data: CalculationInput,
    document: PolicyDocument,
) -> None:
    action_column, download_column = st.columns(2)
    with action_column:
        if st.button(
            "查看相关政策原文",
            key="view_policy_source",
            width="stretch",
        ):
            st.query_params["policy_id"] = document.id
            st.query_params["manual_policy_type"] = document.policy_type.value
            st.switch_page(str(PROJECT_ROOT / "pages" / "1_政策检索.py"))
    with download_column:
        st.download_button(
            "下载 Excel 测算单",
            data=st.session_state["excel_bytes"],
            file_name=f"医保报销测算单_{data.settlement_date.isoformat()}.xlsx",
            mime=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            ),
            width="stretch",
            key="download_workbook",
        )


def _render_rule_gap(match: RuleMatch) -> None:
    gap = match.gap
    st.warning(f"条件不足：{match.warning}")
    if gap is None:
        return
    missing_fields = (
        "\n".join(f"- `{field}`" for field in gap.missing_fields)
        or "- 未单列字段"
    )
    missing_conditions = (
        "\n".join(f"- {condition}" for condition in gap.missing_conditions)
        or "- 未单列条件"
    )
    documents = (
        "\n".join(
            f"- `{document_id}`" for document_id in gap.policy_document_ids
        )
        or "- 暂无关联政策文档"
    )
    st.markdown(
        f"""
### 匹配状态：条件不足

系统找到了该参保地的政策缺口，但缺少官方测算所需的完整参数。
下方仅提供明确标注的课程演示粗估。

**缺失字段**

{missing_fields}

**缺失条件**

{missing_conditions}

**可继续检索的政策文档**

{documents}
"""
    )


def _render_non_computable_match(
    match: RuleMatch,
    data: CalculationInput,
    units: list[SearchUnit],
    catalog: RegionCatalog,
) -> None:
    if match.status is RuleMatchStatus.condition_insufficient:
        _render_rule_gap(match)
        return

    if match.status is RuleMatchStatus.expired_only:
        effective_to = (
            match.rule.effective_to.isoformat()
            if match.rule is not None and match.rule.effective_to is not None
            else "未注明"
        )
        st.warning(
            f"规则已失效：{match.warning} 失效日期：{effective_to}。"
        )
        if match.candidate_rule_ids:
            st.markdown(
                "**已找到的候选规则：** "
                + "、".join(f"`{rule_id}`" for rule_id in match.candidate_rule_ids)
            )
        return

    region = catalog.get(data.insured_region_code)
    if _has_searchable_policy(data.insured_region_code, units, catalog):
        st.info(
            f"仅可检索：{region.code}（{region.name}）有相关政策原文，"
            "但尚未整理出符合当前险种、人员类别、备案类型、医院等级和"
            "结算范围的可计算规则。"
        )
        return

    st.warning(
        f"暂无规则：{region.code}（{region.name}）当前没有可检索的相关政策"
        "，也没有已核验的测算规则。"
    )


def _render_range_result(
    data: CalculationInput,
    result: ReimbursementRange,
    documents: dict[str, PolicyDocument],
) -> None:
    missing_conditions = "、".join(result.missing_conditions) or "细分条件"
    st.divider()
    st.markdown(
        f"""
### 测算结论（范围）

**基金预计支付：** {format_fen(result.fund_payment_min_fen)} –
{format_fen(result.fund_payment_max_fen)}

**个人负担预计：** {format_fen(result.personal_total_min_fen)} –
{format_fen(result.personal_total_max_fen)}

当前缺少**{missing_conditions}**，系统只对同一条政策下仍有效的合法候选
规则分别计算，再取基金支付和个人负担的最小值与最大值。本年度第
**{data.hospitalization_sequence}** 次住院。
"""
    )

    st.markdown("### 候选规则及计算摘要")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "规则 ID": candidate.rule_id,
                    "年龄下限": (
                        candidate.rule.age_min
                        if candidate.rule.age_min is not None
                        else "不限"
                    ),
                    "年龄上限": (
                        candidate.rule.age_max
                        if candidate.rule.age_max is not None
                        else "不限"
                    ),
                    "缴费档次": candidate.rule.contribution_tier or "不限",
                    "退休批次": candidate.rule.retirement_batch or "不限",
                    "医院子类型": candidate.rule.hospital_subtype or "不限",
                    "基金支付（元）": format_fen(
                        candidate.result.basic_payment_fen
                    ),
                    "个人负担（元）": format_fen(
                        candidate.result.personal_total_fen
                    ),
                }
                for candidate in result.candidate_results
            ]
        ),
        hide_index=True,
        width="stretch",
    )

    for candidate in result.candidate_results:
        candidate_document_ids = {
            document_id
            for document_id in (
                candidate.rule.source_document_id,
                *(
                    evidence.document_id
                    for evidence in candidate.rule.evidence
                ),
            )
            if document_id
        }
        candidate_documents = [
            documents[document_id]
            for document_id in sorted(candidate_document_ids)
            if document_id in documents
        ]
        step_summary = "；".join(
            f"{step.name} "
            + (
                format_fen(step.output_fen)
                if step.output_fen is not None
                else "—"
            )
            for step in candidate.result.steps
        )
        policy_links = "；".join(
            (
                f"[{document.title}]({document.source_url})"
                if document.source_url
                else document.title
            )
            for document in candidate_documents
        )
        st.markdown(
            f"""
#### 候选规则 `{candidate.rule_id}`

- 基金预计支付：{format_fen(candidate.result.basic_payment_fen)}
- 个人负担预计：{format_fen(candidate.result.personal_total_fen)}
- 计算摘要：{step_summary}
- 政策依据：{policy_links or "未关联政策文档"}
"""
        )
        if candidate_documents:
            with st.expander("查看该候选规则的政策证据"):
                _render_policy_basis(
                    candidate.rule,
                    candidate_documents[0],
                )

    if result.warnings:
        st.warning("；".join(result.warnings))
    st.info(
        "范围结果仅反映页面未填写的细分条件可能带来的差异，"
        "不包含大病保险、医疗救助、目录差异和特殊人群待遇。"
        "实际报销金额以参保地医保部门正式核定为准。"
    )
    excel_bytes = st.session_state.get("excel_bytes")
    if isinstance(excel_bytes, bytes):
        st.download_button(
            "下载范围测算 Excel",
            data=excel_bytes,
            file_name="异地就医医保范围测算.xlsx",
            mime=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            ),
            key="download_range_workbook",
        )
    if st.session_state.get("history_save_error"):
        st.warning(
            "范围结果已显示，但未能保存到测算历史："
            f"{st.session_state['history_save_error']}"
        )
    elif st.session_state.get("history_record_id") is not None:
        st.caption(
            f"已保存为匿名历史记录 #{st.session_state['history_record_id']}。"
        )


def _render_rough_result(
    data: CalculationInput,
    result: RoughReimbursementEstimate,
) -> None:
    fund_range = (
        f"{format_fen(result.fund_payment_min_fen)} – "
        f"{format_fen(result.fund_payment_max_fen)}"
    )
    personal_range = (
        f"{format_fen(result.personal_total_min_fen)} – "
        f"{format_fen(result.personal_total_max_fen)}"
    )
    st.divider()
    st.markdown(
        f"""
### 测算结论（课程演示粗估）

**基金支付粗估：** {fund_range}

**个人负担粗估：** {personal_range}

**政策范围内费用：** {format_fen(result.policy_scope_fen)}

**估算公式：**

- 基金支付下限：政策范围内费用 × 40%
- 基金支付上限：政策范围内费用 × 70%

本年度第 **{data.hospitalization_sequence}** 次住院。
"""
    )
    st.warning(
        "课程演示粗估：40% 和 70% 不是官方政策比例。估算未考虑起付线、"
        "人员类别、险种、备案折扣、医院等级、年度限额、目录差异、"
        "大病保险和医疗救助等因素。"
    )
    st.info(
        "该区间只用于课程展示，帮助在官方参数不足时仍得到一个"
        "可比较的金额范围，不能作为真实医保结算或报销依据。"
    )
    for assumption in result.assumptions:
        st.caption(assumption)

    excel_bytes = st.session_state.get("excel_bytes")
    if isinstance(excel_bytes, bytes):
        st.download_button(
            "下载粗估 Excel",
            data=excel_bytes,
            file_name="异地就医医保课程粗估.xlsx",
            mime=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            ),
            key="download_rough_workbook",
        )
    if st.session_state.get("history_save_error"):
        st.warning(
            "粗估结果已显示，但未能保存到测算历史："
            f"{st.session_state['history_save_error']}"
        )
    elif st.session_state.get("history_record_id") is not None:
        st.caption(
            f"已保存为匿名历史记录 #{st.session_state['history_record_id']}。"
        )


def _render_result(
    data: CalculationInput,
    result: CalculationResult,
    rule: PolicyRule,
    document: PolicyDocument,
) -> None:
    st.divider()
    st.markdown(
        f"""
### 测算结论

**基本医保基金估算支付：** {format_fen(result.basic_payment_fen)}

**个人负担合计：** {format_fen(result.personal_total_fen)}

结果来自已匹配规则 `{rule.id}`（版本 `{rule.version}`），
本年度第 **{data.hospitalization_sequence}** 次住院。
金额按“政策范围内费用 → 起付线 → 支付段比例 → 限额修正”计算。
"""
    )

    st.markdown("### 计算过程")
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "步骤": step.name,
                    "输入": "；".join(
                        f"{name}={value}"
                        for name, value in step.input_values.items()
                    ),
                    "公式": step.formula,
                    "输出（分）": step.output_fen,
                    "输出（元）": (
                        format_fen(step.output_fen)
                        if step.output_fen is not None
                        else "—"
                    ),
                    "规则 ID": step.rule_id,
                }
                for step in result.steps
            ]
        ),
        hide_index=True,
        width="stretch",
    )

    if result.tier_breakdown:
        st.markdown("### 分支付段比例")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "支付段": tier.label,
                        "支付段金额（元）": format_fen(tier.amount_fen),
                        "原始比例": _format_rate(tier.original_rate),
                        "调整百分点": _format_points(
                            tier.rate_adjustment_points
                        ),
                        "有效比例": _format_rate(tier.effective_rate),
                        "本段支付额（元）": format_fen(tier.payment_fen),
                        "证据 ID": "、".join(tier.evidence_ids),
                    }
                    for tier in result.tier_breakdown
                ]
            ),
            hide_index=True,
            width="stretch",
        )

    st.plotly_chart(
        build_cost_breakdown_chart(result),
        width="stretch",
        config={"displayModeBar": False},
    )

    st.markdown("### 政策依据")
    _render_policy_basis(rule, document)

    if result.warnings:
        st.warning("；".join(result.warnings))
    if st.session_state.get("history_save_error"):
        st.warning(
            "历史记录未保存，但本次测算结果和 Excel 下载仍可正常使用。"
        )
    elif st.session_state.get("history_record_id") is not None:
        st.success("本次测算已保存到当前浏览器会话。")

    _render_result_actions(data, document)

    st.info(
        "免责声明：本页面用于 Python 课程展示，不构成医保经办结论。"
        "实际报销金额以参保地医保部门正式核定和医疗机构结算为准。"
    )


st.set_page_config(
    page_title="报销测算 · 异地就医课程演示",
    page_icon="🧮",
    layout="wide",
)
st.title("报销测算")
st.caption(DEMO_DISCLAIMER)
st.info(
    "本次历史仅保存在当前浏览器会话，刷新后可能丢失。"
    "请及时下载 Excel 留存本次测算。"
)

try:
    runtime = get_runtime()
    catalog = RegionCatalog.from_file(
        DEFAULT_POLICIES_DIR.parent / "catalog" / "regions.json"
    )
    units = runtime.repository.list_search_units()
    rules = runtime.repository.list_rules()
    gaps = runtime.repository.list_rule_gaps()
except RuntimeUnavailable as exc:
    st.error(str(exc))
    st.stop()

selectable_regions = _selectable_regions(catalog)
if not selectable_regions:
    st.error("地区目录中没有可用于测算选择的城市。")
    st.stop()

region_labels = [
    f"{region.code}（{region.name}）" for region in selectable_regions
]
default_insured = _region_label_for_code(
    st.query_params.get("insured_region", "110000"),
    region_labels,
    region_labels[0],
)
default_treatment = _region_label_for_code(
    st.query_params.get("treatment_region", "110000"),
    region_labels,
    region_labels[0],
)

st.markdown("### 1. 选择参保与就医条件")
insurance_label = st.selectbox(
    "基本医疗保险类型",
    list(INSURANCE_LABELS),
    key="insurance_type",
)
insurance_type = INSURANCE_LABELS[insurance_label]

with st.form("calculation_form"):
    region_column, treatment_column = st.columns(2)
    with region_column:
        insured_label = st.selectbox(
            "参保地",
            region_labels,
            index=region_labels.index(default_insured),
            key="insured_region_code",
        )
    with treatment_column:
        treatment_label = st.selectbox(
            "就医地",
            region_labels,
            index=region_labels.index(default_treatment),
            key="treatment_region_code",
        )

    person_options = list(PERSON_LABELS[insurance_type])
    if st.session_state.get("person_category") not in person_options:
        st.session_state["person_category"] = person_options[0]
    person_label = st.selectbox(
        "人员类别",
        person_options,
        key="person_category",
    )

    filing_column, hospital_column, sequence_column, date_column = st.columns(4)
    with filing_column:
        filing_label = st.selectbox(
            "备案类型",
            list(FILING_LABELS),
            key="filing_type",
        )
    with hospital_column:
        hospital_label = st.selectbox(
            "就医医院等级",
            list(HOSPITAL_LABELS),
            index=list(HOSPITAL_LABELS).index("二级医院"),
            key="hospital_level",
        )
    with sequence_column:
        hospitalization_sequence = st.number_input(
            "本年度第几次住院",
            min_value=1,
            value=1,
            step=1,
            help="用于匹配第一次、第二次及以后等不同起付线规则。",
            key="hospitalization_sequence",
        )
    with date_column:
        settlement_date = st.date_input(
            "结算日期",
            value=date.today(),
            key="settlement_date",
        )

    st.markdown("### 2. 可选细分条件")
    st.caption(
        "不填写时，系统只按同一政策下有效的合法候选规则估算范围；"
        "填写后优先显示精确结果。"
    )
    optional_columns = st.columns(4)
    with optional_columns[0]:
        age_text = st.text_input(
            "年龄（可选）",
            value="",
            placeholder="留空表示未提供",
            key="age",
        )
    with optional_columns[1]:
        contribution_tier_label = st.selectbox(
            "缴费档次（可选）",
            [
                NO_OPTIONAL_CONDITION,
                *_optional_rule_values(rules, "contribution_tier"),
            ],
            key="contribution_tier",
        )
    with optional_columns[2]:
        retirement_batch_label = st.selectbox(
            "退休批次（可选）",
            [
                NO_OPTIONAL_CONDITION,
                *_optional_rule_values(rules, "retirement_batch"),
            ],
            key="retirement_batch",
        )
    with optional_columns[3]:
        hospital_subtype_label = st.selectbox(
            "医院子类型（可选）",
            [
                NO_OPTIONAL_CONDITION,
                *_optional_rule_values(rules, "hospital_subtype"),
            ],
            key="hospital_subtype",
        )

    st.markdown("### 3. 填写本次医疗费用（元）")
    total_column, full_self_pay_column = st.columns(2)
    with total_column:
        total_cost_yuan = st.text_input(
            "医疗总费用",
            value="12000.00",
            help="可替换为自己的课堂案例。",
            key="total_cost_yuan",
        )
    with full_self_pay_column:
        full_self_pay_yuan = st.text_input(
            "目录外全自费",
            value="1200.00",
            help="完全不属于医保目录范围、由个人承担的费用。",
            key="full_self_pay_yuan",
        )

    partial_column, cap_column = st.columns(2)
    with partial_column:
        partial_first_self_pay_yuan = st.text_input(
            "乙类先自付",
            value="600.00",
            help="乙类项目先由个人按规定比例承担的部分。",
            key="partial_first_self_pay_yuan",
        )
    with cap_column:
        remaining_cap_yuan = st.text_input(
            "本年度剩余医保限额（可选）",
            value="",
            placeholder="留空表示按规则年度限额计算",
            key="remaining_cap_yuan",
        )

    submitted = st.form_submit_button(
        "开始测算",
        type="primary",
        width="stretch",
        key="calculate",
    )

if submitted:
    _clear_result()
    try:
        total_cost_fen = parse_yuan_to_fen(total_cost_yuan)
        full_self_pay_fen = parse_yuan_to_fen(full_self_pay_yuan)
        partial_first_self_pay_fen = parse_yuan_to_fen(
            partial_first_self_pay_yuan
        )
        remaining_cap_fen = (
            parse_yuan_to_fen(remaining_cap_yuan)
            if remaining_cap_yuan.strip()
            else None
        )
        age = _parse_optional_age(age_text)
        data = CalculationInput(
            insured_region_code=insured_label.split("（", maxsplit=1)[0],
            treatment_region_code=treatment_label.split("（", maxsplit=1)[0],
            insurance_type=insurance_type,
            person_category=PERSON_LABELS[insurance_type][person_label],
            filing_type=FILING_LABELS[filing_label],
            hospital_level=HOSPITAL_LABELS[hospital_label],
            settlement_date=settlement_date,
            hospitalization_sequence=hospitalization_sequence,
            total_cost_fen=total_cost_fen,
            full_self_pay_fen=full_self_pay_fen,
            partial_first_self_pay_fen=partial_first_self_pay_fen,
            remaining_cap_fen=remaining_cap_fen,
            age=age,
            contribution_tier=_selected_optional_value(
                contribution_tier_label
            ),
            retirement_batch=_selected_optional_value(
                retirement_batch_label
            ),
            hospital_subtype=_selected_optional_value(
                hospital_subtype_label
            ),
        )
    except (ValueError, ValidationError) as exc:
        message = _first_error(exc) if isinstance(exc, ValidationError) else str(exc)
        st.error(message)
    else:
        match = match_policy_rule(data, rules, gaps, catalog)
        if match.status is RuleMatchStatus.range_estimated:
            try:
                candidate_documents = _documents_for_rules(
                    match.rules,
                    runtime.repository,
                )
                range_result = calculate_reimbursement_range(
                    data,
                    match.rules,
                    candidate_documents,
                    match.missing_conditions,
                )
            except ValueError as exc:
                st.error(f"范围估算失败：{exc}")
                _store_rough_result(data, gaps)
            else:
                st.success(
                    "范围可计算：缺少细分条件，已展示合法候选规则的范围。"
                )
                if match.warning:
                    st.warning(match.warning)
                st.session_state["calculation_data"] = data
                st.session_state["calculation_outcome"] = range_result
                st.session_state["calculation_range"] = range_result
                st.session_state["calculation_rules"] = match.rules
                st.session_state["excel_bytes"] = build_calculation_workbook(
                    data,
                    range_result,
                    rule=match.rules[0],
                    documents=candidate_documents,
                    rule_gaps=gaps,
                )
                try:
                    history = history_module.create_history_repository(
                        "default",
                        runtime_module.DEFAULT_DB_PATH,
                        st.session_state,
                    )
                    record_id = history.save(
                        data,
                        range_result,
                        match.rules[0],
                        next(iter(candidate_documents.values()), None),
                    )
                except Exception as exc:
                    st.session_state["history_save_error"] = str(exc)
                    st.session_state["history_record_id"] = None
                else:
                    st.session_state["history_save_error"] = None
                    st.session_state["history_record_id"] = record_id
        elif (
            match.status is not RuleMatchStatus.matched
            or match.rule is None
        ):
            _render_non_computable_match(match, data, units, catalog)
            _store_rough_result(data, gaps)
        else:
            rule = match.rule
            document = runtime.repository.get_document(rule.source_document_id)
            if document is None:
                st.error(
                    "已匹配测算规则，但找不到对应政策依据，"
                    "改用课程演示粗估。"
                )
                _store_rough_result(data, gaps)
            else:
                try:
                    result = calculate_reimbursement(data, rule)
                except ValueError as exc:
                    st.error(f"规则参数不完整，无法计算：{exc}")
                    _store_rough_result(data, gaps)
                else:
                    st.success("可计算：已找到当前条件对应的有效规则。")
                    if match.warning:
                        st.warning(match.warning)
                    st.session_state["calculation_data"] = data
                    st.session_state["calculation_outcome"] = result
                    st.session_state["calculation_result"] = result
                    st.session_state["calculation_rule"] = rule
                    st.session_state["calculation_document"] = document
                    st.session_state["excel_bytes"] = (
                        build_calculation_workbook(
                            data,
                            result,
                            rule,
                            document,
                            rule_gaps=gaps,
                        )
                    )
                    try:
                        history = history_module.create_history_repository(
                            "default",
                            runtime_module.DEFAULT_DB_PATH,
                            st.session_state,
                        )
                        record_id = history.save(
                            data,
                            result,
                            rule,
                            document,
                        )
                    except Exception as exc:
                        st.session_state["history_save_error"] = str(exc)
                    else:
                        st.session_state["history_record_id"] = record_id

data = st.session_state.get("calculation_data")
outcome = st.session_state.get("calculation_outcome")
result = st.session_state.get("calculation_result")
range_result = st.session_state.get("calculation_range")
rough_result = st.session_state.get("calculation_rough")
rule = st.session_state.get("calculation_rule")
document = st.session_state.get("calculation_document")

if (
    isinstance(result, CalculationResult)
    and data is not None
    and rule is not None
    and document is not None
):
    _render_result(data, result, rule, document)
elif isinstance(range_result, ReimbursementRange) and data is not None:
    try:
        range_documents = _documents_for_rules(
            [
                candidate.rule
                for candidate in range_result.candidate_results
            ],
            runtime.repository,
        )
    except ValueError as exc:
        st.error(str(exc))
    else:
        _render_range_result(data, range_result, range_documents)
elif isinstance(rough_result, RoughReimbursementEstimate) and data is not None:
    _render_rough_result(data, rough_result)
elif submitted and outcome is None:
    st.info("请先修正上方输入错误，再重新测算。")
