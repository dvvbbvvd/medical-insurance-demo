"""政策检索、意图识别解释与原文追溯页面。"""

# Streamlit 从项目根目录执行页面脚本，因此先补充 src 搜索路径再导入业务模块。
# ruff: noqa: E402

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import streamlit as st

from medical_insurance.config import DEMO_DISCLAIMER, POLICY_TYPE_LABELS
from medical_insurance.intent_baseline import classify_keyword
from medical_insurance.interpretation import render_interpretation
from medical_insurance.models import PolicyType, RegionRole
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

region_names: dict[str, str] = {}
for unit in units:
    region_names.setdefault(unit.region_code, unit.region_name)
region_labels = [
    f"{code}（{region_names[code]}）" for code in sorted(region_names)
]

query_default = st.query_params.get("query", "")
insured_default = st.query_params.get("insured_region", "全部地区")
treatment_default = st.query_params.get("treatment_region", "全部地区")
type_default_code = st.query_params.get("manual_policy_type", "")
type_default = (
    POLICY_TYPE_LABELS.get(type_default_code, "自动识别")
    if type_default_code
    else "自动识别"
)

with st.sidebar:
    st.header("筛选条件")
    st.text_input(
        "用一句话描述你的问题",
        value=query_default,
        placeholder="例如：异地就医备案要准备什么",
        key="query",
    )
    insured_choice = st.selectbox(
        "参保地",
        ["全部地区", *region_labels],
        index=(
            ["全部地区", *region_labels].index(insured_default)
            if insured_default in ["全部地区", *region_labels]
            else 0
        ),
        key="insured_region",
    )
    treatment_choice = st.selectbox(
        "就医地",
        ["全部地区", *region_labels],
        index=(
            ["全部地区", *region_labels].index(treatment_default)
            if treatment_default in ["全部地区", *region_labels]
            else 0
        ),
        key="treatment_region",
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


def _region_code(choice: str) -> str | None:
    if choice == "全部地区":
        return None
    return choice.split("（", maxsplit=1)[0]


def _policy_type(choice: str) -> PolicyType | None:
    if choice == "自动识别":
        return None
    reverse_labels = {label: value for value, label in POLICY_TYPE_LABELS.items()}
    return PolicyType(reverse_labels[choice])


def _ordered_choices() -> list[str]:
    return ["全部地区", *region_labels]


def _is_official_policy(unit: object) -> bool:
    return bool(getattr(unit, "source_url", "")) and not getattr(
        unit, "issuer", ""
    ).startswith("虚构演示")


insured_code = _region_code(insured_choice)
treatment_code = _region_code(treatment_choice)
manual_type = _policy_type(manual_choice)
query = st.session_state["query"].strip()

prediction = None
baseline = None
if query:
    prediction = runtime.classifier.classify(query, manual_intent=manual_type)
    baseline = classify_keyword(query)

results = runtime.search_service.search(
    query,
    insured_region_code=insured_code,
    treatment_region_code=treatment_code,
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

if not query:
    st.markdown("### 最近更新政策")
elif not results:
    st.info("没有匹配结果。请保留当前问题，尝试更换关键词或减少地区、类型筛选。")

for rank, result in enumerate(results, start=1):
    unit = result.unit
    source_label = "官方政策" if _is_official_policy(unit) else "虚构演示"
    st.markdown(
        f"""
### {rank}. {unit.document_title}

**{source_label} · {policy_type_zh(unit.policy_type)} · {unit.region_name} · {unit.heading}**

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
- 生效日期：{unit.effective_from.isoformat()}
- 失效日期：{unit.effective_to.isoformat() if unit.effective_to else "未注明"}
- 政策版本：{unit.version}
"""
        )
        st.markdown(f"**原文段落：** {unit.text}")

        document = runtime.repository.get_document(unit.document_id)
        has_related_rules = False
        if document is not None:
            interpretation = render_interpretation(
                document,
                runtime.repository.list_rules(),
            )
            has_related_rules = bool(interpretation.related_rules)
            st.markdown("#### 政策解读")
            st.markdown("**适用条件：** " + "；".join(interpretation.applicable_conditions))
            st.markdown("**办理提示：** " + "；".join(interpretation.filing_tips))
            st.markdown("**待遇要点：** " + "；".join(interpretation.benefit_points))
            st.markdown("**注意事项：** " + "；".join(interpretation.cautions))
            for rule in interpretation.related_rules:
                rate = f"{rule.reimbursement_rate * 100:.2f}%"
                cap = (
                    format_fen(rule.annual_cap_fen)
                    if rule.annual_cap_fen is not None
                    else "未设置"
                )
                st.caption(
                    f"相关规则 {rule.rule_id}：起付线 {format_fen(rule.deductible_fen)}，"
                    f"支付比例 {rate}，年度限额 {cap}，版本 {rule.version}。"
                )

        if unit.source_url:
            st.markdown(f"[查看官方原文]({unit.source_url})")

        if has_related_rules and st.button(
            "带此政策去测算",
            key=f"carry-to-calculation-{unit.document_id}-{unit.anchor}",
        ):
            insured_value = (
                unit.region_code
                if unit.region_role in {RegionRole.insured, RegionRole.both}
                else ""
            )
            treatment_value = (
                unit.region_code
                if unit.region_role in {RegionRole.treatment, RegionRole.both}
                else ""
            )
            st.query_params["insured_region"] = insured_value
            st.query_params["treatment_region"] = treatment_value
            st.query_params["manual_policy_type"] = unit.policy_type.value
            target_page = PROJECT_ROOT / "pages" / "2_报销测算.py"
            if target_page.exists():
                st.switch_page(str(target_page))
            else:
                st.info(
                    "已将地区和政策类型写入查询参数；报销测算页将在后续任务中接入。"
                )
        elif not has_related_rules and _is_official_policy(unit):
            st.caption(
                f"{unit.region_name}当前仅提供官方政策检索，"
                "不提供真实金额测算。"
            )
