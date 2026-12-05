"""政策检索、意图识别解释与原文追溯页面。"""

# Streamlit 从项目根目录执行页面脚本，因此先补充 src 搜索路径再导入业务模块。
# ruff: noqa: E402

from __future__ import annotations

import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import streamlit as st

from medical_insurance.config import (
    DEFAULT_POLICIES_DIR,
    DEMO_DISCLAIMER,
    POLICY_TYPE_LABELS,
)
from medical_insurance.intent_baseline import classify_keyword
from medical_insurance.interpretation import render_interpretation
from medical_insurance.models import PolicyType, RegionLevel, RegionRole
from medical_insurance.regions import RegionCatalog
from medical_insurance.ui.formatting import format_fen, policy_type_zh
from medical_insurance.ui.runtime import RuntimeUnavailable, get_runtime

IMPORT_COMMAND = (
    r".\.venv\Scripts\python.exe scripts\import_policy_package.py --db data\demo.db"
)
METHOD_LABELS = {
    "model": "模型",
    "keyword": "关键词回退",
    "manual": "手动纠正",
    "fallback": "安全兜底",
}
REGION_CODE_PATTERN = re.compile(r"^\s*(\d{6})")

st.set_page_config(
    page_title="政策检索 · 异地就医课程演示",
    page_icon="🔎",
    layout="wide",
)
st.title("政策检索")
st.warning(DEMO_DISCLAIMER)

try:
    runtime = get_runtime()
    package = runtime.repository.get_package_info()
    units = runtime.repository.list_search_units()
except RuntimeUnavailable as exc:
    st.error(str(exc))
    st.stop()

if package is None or not units:
    st.warning("当前政策库为空，检索功能暂时不可用。请先导入政策包。")
    st.code(IMPORT_COMMAND, language="powershell")
    st.stop()

try:
    region_catalog = RegionCatalog.from_file(
        DEFAULT_POLICIES_DIR.parent / "catalog" / "regions.json"
    )
except (OSError, ValueError):
    region_catalog = RegionCatalog(runtime.repository.list_regions())

all_regions = region_catalog.all()
provinces = [region for region in all_regions if region.level is RegionLevel.province]
if not provinces:
    st.error("地区目录为空，无法初始化政策检索。请检查地区目录文件。")
    st.stop()

province_names = [region.name for region in provinces]
province_by_name = {region.name: region for region in provinces}
cities_by_province = {
    province.code: [
        region
        for region in all_regions
        if region.level is RegionLevel.city
        and region.parent_code == province.code
    ]
    for province in provinces
}
rules = runtime.repository.list_rules()
rule_gaps = runtime.repository.list_rule_gaps()

query_default = st.query_params.get("query", "")
insured_default = st.query_params.get("insured_region", "")
treatment_default = st.query_params.get("treatment_region", "")
type_default_code = st.query_params.get("manual_policy_type", "")
type_default = (
    POLICY_TYPE_LABELS.get(type_default_code, "自动识别")
    if type_default_code
    else "自动识别"
)


def _query_region_code(value: str) -> str | None:
    match = REGION_CODE_PATTERN.match(value)
    if match is None:
        return None
    code = match.group(1)
    try:
        region_catalog.get(code)
    except KeyError:
        return None
    return code


def _initial_region_selection() -> tuple[str, str]:
    for query_value in (insured_default, treatment_default):
        code = _query_region_code(query_value)
        if code is None:
            continue
        region = region_catalog.get(code)
        if region.level is RegionLevel.city:
            assert region.parent_code is not None
            return region.parent_code, region.code
        if cities_by_province[region.code]:
            return region.code, "全部城市"
        return region.code, "全部城市"
    return "全部省份", "全部城市"


initial_province, initial_city = _initial_region_selection()

with st.sidebar:
    st.header("筛选条件")
    st.text_input(
        "用一句话描述你的问题",
        value=query_default,
        placeholder="例如：异地就医备案要准备什么",
        key="query",
    )
    province_choice = st.selectbox(
        "省级地区",
        ["全部省份", *province_names],
        index=(
            ["全部省份", *province_names].index(initial_province)
            if initial_province in ["全部省份", *province_names]
            else 0
        ),
        key="省级地区",
    )
    selected_province = province_by_name.get(province_choice)
    city_options = (
        ["全部城市", *[region.name for region in cities_by_province[selected_province.code]]]
        if selected_province is not None
        else ["全部城市"]
    )
    city_choice = st.selectbox(
        "城市（可选）",
        city_options,
        index=(
            city_options.index(initial_city)
            if initial_city in city_options
            else 0
        ),
        key="城市（可选）",
        help="只选省级地区时检索省级政策；选择具体城市后可进一步测算。",
    )
    manual_choice = st.selectbox(
        "政策类型",
        ["自动识别", *POLICY_TYPE_LABELS.values()],
        index=(
            ["自动识别", *POLICY_TYPE_LABELS.values()].index(type_default)
        ),
        help="手动选择后会覆盖模型建议，并作为硬筛选条件。",
        key="manual_policy_type",
    )
    st.checkbox(
        "纳入通用政策",
        value=True,
        key="include_general",
    )
    st.button("搜索政策", type="primary", width="stretch", key="search")
    st.caption(f"当前政策包：{package.name} · {package.version}")


def _policy_type(choice: str) -> PolicyType | None:
    if choice == "自动识别":
        return None
    reverse_labels = {label: value for value, label in POLICY_TYPE_LABELS.items()}
    return PolicyType(reverse_labels[choice])


def _is_official_policy(unit: object) -> bool:
    return bool(getattr(unit, "source_url", "")) and not getattr(
        unit, "issuer", ""
    ).startswith("虚构演示")


def _rule_region_code(rule: object) -> str:
    return str(
        getattr(rule, "region_code", "")
        or getattr(rule, "insured_region_code", "")
    )


def _has_computable_rule(region_code: str) -> bool:
    return any(_rule_region_code(rule) == region_code for rule in rules)


def _has_rule_gap(region_code: str) -> bool:
    return any(gap.region_code == region_code for gap in rule_gaps)


def _policy_scope_label(unit: object) -> str:
    if getattr(unit, "region_role", None) is RegionRole.general:
        return "国家通用政策"
    code = getattr(unit, "region_code", "")
    try:
        region = region_catalog.get(code)
    except KeyError:
        return "地区政策"
    return "城市政策" if region.level is RegionLevel.city else "省级政策"


def _document_coverage_labels(unit: object) -> list[str]:
    if selected_city_code is None:
        return ["仅可检索"]
    document_id = str(getattr(unit, "document_id", ""))
    labels: list[str] = []
    if any(
        _rule_region_code(rule) == selected_city_code
        and rule.source_document_id == document_id
        for rule in rules
    ):
        labels.append("可测算")
    if any(
        gap.region_code == selected_city_code
        and (
            not gap.policy_document_ids
            or document_id in gap.policy_document_ids
        )
        for gap in rule_gaps
    ):
        labels.append("条件不足")
    return labels or ["仅可检索"]


def _format_rate(rate: object) -> str:
    return f"{rate * 100:.2f}%"


def _related_rule_caption(rule: object) -> str:
    if rule.reimbursement_rate is not None:
        rate_text = _format_rate(rule.reimbursement_rate)
    elif rule.payment_tiers:
        rate_text = "按支付段计算"
    else:
        rate_text = "政策原文未说明"

    tier_details = "；".join(
        (
            f"{tier.label}：{format_fen(tier.lower_fen)}"
            f"至{format_fen(tier.upper_fen) if tier.upper_fen is not None else '以上'}，"
            f"原始比例 {_format_rate(tier.rate)}"
        )
        for tier in rule.payment_tiers
    )
    adjustment = (
        f"，比例调整 {rule.rate_adjustment_points:+} 个百分点"
        if rule.rate_adjustment_points != 0
        else ""
    )
    cap_value = getattr(rule, "annual_limit_fen", None)
    if cap_value is None:
        cap_value = getattr(rule, "annual_cap_fen", None)
    cap = format_fen(cap_value) if cap_value is not None else "未设置"
    tier_copy = f"；支付段：{tier_details}" if tier_details else ""
    return (
        f"相关规则 {rule.rule_id}：起付线 {format_fen(rule.deductible_fen)}，"
        f"支付比例 {rate_text}{adjustment}，年度限额 {cap}，"
        f"版本 {rule.version}{tier_copy}。"
    )


city_by_name = (
    {region.name: region for region in cities_by_province[selected_province.code]}
    if selected_province is not None
    else {}
)
selected_city = city_by_name.get(city_choice)
selected_city_code = (
    selected_city.code
    if selected_city is not None
    else (
        selected_province.code
        if selected_province is not None
        and not cities_by_province[selected_province.code]
        else None
    )
)
selected_region_code = (
    selected_city_code or selected_province.code
    if selected_province is not None
    else None
)
manual_type = _policy_type(manual_choice)
query = st.session_state["query"].strip()

prediction = None
baseline = None
if query:
    prediction = runtime.classifier.classify(query, manual_intent=manual_type)
    baseline = classify_keyword(query)

results = runtime.search_service.search(
    query,
    insured_region_code=selected_region_code,
    treatment_region_code=selected_region_code,
    manual_policy_type=manual_type,
    intent_preference=prediction,
    include_general=st.session_state["include_general"],
    limit=10,
)

if query and prediction is not None and baseline is not None:
    method_label = METHOD_LABELS[prediction.method]
    model_evidence = (
        "、".join(prediction.evidence)
        if prediction.method == "model"
        else "本次未使用模型"
    )
    ranking_changed = (
        "已改变"
        if any(result.intent_likely_changed_order for result in results)
        else "未改变"
    )
    with st.expander("识别过程", expanded=False):
        st.markdown(
            f"""
**原始问题：** {query}

**系统识别：** {policy_type_zh(prediction.intent)}
（{method_label}，模型版本 `{prediction.model_version}`）

**置信度：** {prediction.confidence:.1%}

**分词结果：** {"、".join(prediction.tokens) if prediction.tokens else "无"}

**关键词基线：** {policy_type_zh(baseline.intent)}；
依据：{"、".join(baseline.evidence) if baseline.evidence else "未命中政策关键词"}

**模型证据：** {model_evidence}

**是否改变排序：** {ranking_changed}
"""
        )
        if prediction.probabilities:
            st.markdown("**分类概率：**")
            st.dataframe(
                [
                    {
                        "问题类型": POLICY_TYPE_LABELS.get(label, label),
                        "概率": f"{probability:.1%}",
                    }
                    for label, probability in sorted(
                        prediction.probabilities.items(),
                        key=lambda item: -item[1],
                    )
                ],
                hide_index=True,
                width="stretch",
            )
        st.caption(
            "模型概率只表示问题类型识别倾向，不代表医保结论的可信度。"
            "手动选择政策类型后会覆盖模型建议，并执行硬筛选。"
        )

if selected_province is not None:
    st.markdown("#### 地区政策范围")
    summary_regions = [
        selected_province,
        *cities_by_province[selected_province.code],
    ]
    for region in summary_regions:
        scope = (
            "城市政策"
            if region.level is RegionLevel.city
            else "省级政策"
        )
        if _has_computable_rule(region.code):
            st.markdown(f"- **{region.name}**：{scope} · **可测算**")
        if _has_rule_gap(region.code):
            st.markdown(f"- **{region.name}**：{scope} · **条件不足**")
        if not _has_computable_rule(region.code) and not _has_rule_gap(region.code):
            st.markdown(f"- **{region.name}**：{scope} · **仅可检索**")

if not query:
    st.markdown("### 最近更新政策")
elif not results:
    st.info("没有匹配结果。请保留当前问题，尝试更换关键词或减少地区、类型筛选。")

for rank, result in enumerate(results, start=1):
    unit = result.unit
    source_label = "官方政策" if _is_official_policy(unit) else "虚构演示"
    policy_scope = _policy_scope_label(unit)
    coverage_labels = "、".join(_document_coverage_labels(unit))
    st.markdown(
        f"""
### {rank}. {unit.document_title}

**{source_label} · {policy_type_zh(unit.policy_type)} · {unit.region_name}**

**{policy_scope} · {unit.heading}**

规则覆盖：**{coverage_labels}**

{result.excerpt}

命中词：{"、".join(result.matched_terms) if result.matched_terms else "最近更新"}
"""
    )
    if result.is_expired:
        st.warning("这条政策在检索日期已失效，仅用于展示和溯源。")

    with st.expander("查看政策详情"):
        st.markdown(
            f"""
- 地区角色：{"、".join(result.region_labels)}
- 文号：{unit.document_number or "未注明"}
- 发布机构：{unit.issuer}
- 发布日期：{unit.published_at.isoformat()}
                - 生效日期：{
                    unit.effective_from.isoformat()
                    if unit.effective_from is not None
                    else "生效日期待核验"
                }
- 失效日期：{unit.effective_to.isoformat() if unit.effective_to else "未注明"}
- 政策版本：{unit.version}
"""
        )
        st.markdown(f"**原文段落：** {unit.text}")

        document = runtime.repository.get_document(unit.document_id)
        matching_city_rules = []
        if document is not None:
            anchors = {section.anchor for section in document.sections}
            interpretation = render_interpretation(
                document,
                rules,
            )
            matching_city_rules = [
                rule
                for rule in rules
                if selected_city_code is not None
                and rule.source_document_id == document.id
                and rule.source_anchor in anchors
                and _rule_region_code(rule) == selected_city_code
            ]
            st.markdown("#### 政策解读")
            st.markdown("**适用条件：** " + "；".join(interpretation.applicable_conditions))
            st.markdown("**办理提示：** " + "；".join(interpretation.filing_tips))
            st.markdown("**待遇要点：** " + "；".join(interpretation.benefit_points))
            st.markdown("**注意事项：** " + "；".join(interpretation.cautions))
            for rule in interpretation.related_rules:
                st.caption(_related_rule_caption(rule))

        if unit.source_url:
            st.markdown(f"[查看官方原文]({unit.source_url})")

        if matching_city_rules and st.button(
            "带此政策去测算",
            key=f"carry-to-calculation-{unit.document_id}-{unit.anchor}",
        ):
            st.query_params["insured_region"] = selected_city_code
            st.query_params["treatment_region"] = selected_city_code
            st.query_params["manual_policy_type"] = unit.policy_type.value
            target_page = PROJECT_ROOT / "pages" / "2_报销测算.py"
            if target_page.exists():
                st.switch_page(str(target_page))
            else:
                st.info(
                    "已将地区和政策类型写入查询参数；报销测算页将在后续任务中接入。"
                )
        elif not matching_city_rules and _is_official_policy(unit):
            st.caption(
                f"{unit.region_name}当前仅提供官方政策检索，"
                "不提供真实金额测算。"
            )
