"""匿名测算历史查看、单条删除和确认后清空页面。"""

# Streamlit 从项目根目录执行页面脚本，因此先补充 src 搜索路径再导入业务模块。
# ruff: noqa: E402

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import pandas as pd
import streamlit as st

import medical_insurance.ui.runtime as runtime
from medical_insurance.config import DEMO_DISCLAIMER, HISTORY_STORAGE_MODE
from medical_insurance.history import create_history_repository
from medical_insurance.models import (
    ReimbursementRange,
    RoughReimbursementEstimate,
)
from medical_insurance.ui.formatting import format_fen
from medical_insurance.ui.runtime import RuntimeUnavailable, get_runtime

st.set_page_config(
    page_title="测算记录 · 异地就医课程演示",
    page_icon="🗂️",
    layout="wide",
)
st.title("测算记录")
st.warning(DEMO_DISCLAIMER)

try:
    app_runtime = get_runtime()
except RuntimeUnavailable as exc:
    st.error(str(exc))
    st.stop()

history_mode = HISTORY_STORAGE_MODE.strip().lower()
uses_session_storage = history_mode in {"session", "public"}
if uses_session_storage:
    st.markdown(
        """
测算记录只保存在当前浏览器会话，刷新后可能丢失；关闭页面也会清空。
记录不写入本机 SQLite 数据库，也不会与其他访客共享。
**测算历史与政策库分开管理**：
删除历史不会删除政策原文，清空政策库也不会自动清空历史。
"""
    )
    clear_confirmation_label = "我确认清空当前浏览器会话中的匿名测算历史"
else:
    st.markdown(
        """
本页只在本机 SQLite 数据库中保存匿名测算快照，不记录姓名、身份证号、
手机号或原始提问。**测算历史与政策库分开管理**：删除历史不会删除政策原文，
清空政策库也不会自动清空历史。
"""
    )
    clear_confirmation_label = "我确认删除本机全部匿名测算历史"

history_repository = create_history_repository(
    HISTORY_STORAGE_MODE,
    runtime.DEFAULT_DB_PATH,
    st.session_state,
)
records = history_repository.list_records()
policy_package = app_runtime.repository.get_package_info()
if policy_package is not None:
    st.caption(
        f"当前只读政策库：{policy_package.name} · {policy_package.version}。"
        "历史记录是当时测算的独立快照。"
    )

if not records:
    st.info("还没有测算记录。请先到“报销测算”页面完成一次演示计算。")
    st.markdown("[前往报销测算](2_报销测算)")
    st.stop()


def _fund_payment_text(result) -> str:
    if isinstance(result, ReimbursementRange):
        return (
            f"{format_fen(result.fund_payment_min_fen)} – "
            f"{format_fen(result.fund_payment_max_fen)}"
        )
    if isinstance(result, RoughReimbursementEstimate):
        return (
            f"{format_fen(result.fund_payment_min_fen)} – "
            f"{format_fen(result.fund_payment_max_fen)}"
        )
    return format_fen(result.basic_payment_fen)


def _personal_total_text(result) -> str:
    if isinstance(result, ReimbursementRange):
        return (
            f"{format_fen(result.personal_total_min_fen)} – "
            f"{format_fen(result.personal_total_max_fen)}"
        )
    if isinstance(result, RoughReimbursementEstimate):
        return (
            f"{format_fen(result.personal_total_min_fen)} – "
            f"{format_fen(result.personal_total_max_fen)}"
        )
    return format_fen(result.personal_total_fen)


st.markdown("### 历史概览")
st.dataframe(
    pd.DataFrame(
        [
            {
                "个人负担合计（元）": _personal_total_text(record.result),
                "记录 ID": record.record_id,
                "保存时间（本地）": record.created_at
                .astimezone()
                .strftime("%Y-%m-%d %H:%M:%S"),
                "就医条件": (
                    f"{record.data.insured_region_code} → "
                    f"{record.data.treatment_region_code}；"
                    f"{record.data.person_category.value}；"
                    f"{record.data.filing_type.value}"
                ),
                "医疗总费用（元）": format_fen(record.data.total_cost_fen),
                "基本医保支付（元）": _fund_payment_text(record.result),
                "规则 ID": record.rule_id,
            }
            for record in records
        ]
    ),
    hide_index=True,
    width="stretch",
)

st.markdown("### 单条删除")
for record in records:
    detail_column, action_column = st.columns([5, 1])
    with detail_column:
        personal_total = _personal_total_text(record.result)
        result_kind = (
            "范围估算"
            if isinstance(record.result, ReimbursementRange)
            else "课程演示粗估"
            if isinstance(record.result, RoughReimbursementEstimate)
            else "精确估算"
        )
        rule_text = (
            f" · 规则 `{record.rule_id}`"
            if record.rule_id
            else ""
        )
        st.markdown(
            f"记录 **#{record.record_id}** · "
            f"{record.data.settlement_date.isoformat()} · "
            f"{record.data.insured_region_code} → "
            f"{record.data.treatment_region_code} · "
            f"{record.data.person_category.value} · "
            f"{record.data.filing_type.value} · "
            f"{result_kind} · "
            f"个人负担 **{personal_total}**"
            f"{rule_text}"
        )
        if isinstance(record.result, ReimbursementRange):
            with st.expander("查看保存时的候选规则明细"):
                st.markdown(
                    f"**基金预计支付：** "
                    f"{format_fen(record.result.fund_payment_min_fen)} – "
                    f"{format_fen(record.result.fund_payment_max_fen)}"
                )
                st.markdown(
                    f"**个人负担预计：** "
                    f"{format_fen(record.result.personal_total_min_fen)} – "
                    f"{format_fen(record.result.personal_total_max_fen)}"
                )
                st.dataframe(
                    pd.DataFrame(
                        [
                            {
                                "候选规则 ID": candidate.rule_id,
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
                                "缴费档次": (
                                    candidate.rule.contribution_tier or "不限"
                                ),
                                "退休批次": (
                                    candidate.rule.retirement_batch or "不限"
                                ),
                                "医院子类型": (
                                    candidate.rule.hospital_subtype or "不限"
                                ),
                                "基金支付（元）": format_fen(
                                    candidate.result.basic_payment_fen
                                ),
                                "个人负担（元）": format_fen(
                                    candidate.result.personal_total_fen
                                ),
                            }
                            for candidate in record.result.candidate_results
                        ]
                    ),
                    hide_index=True,
                    width="stretch",
                )
        if isinstance(record.result, RoughReimbursementEstimate):
            fund_range = (
                f"{format_fen(record.result.fund_payment_min_fen)} – "
                f"{format_fen(record.result.fund_payment_max_fen)}"
            )
            st.markdown(
                f"""
**基金支付粗估：** {fund_range}

**政策范围内费用：** {format_fen(record.result.policy_scope_fen)}

**估算公式：** 政策范围内费用 × 40% 至 × 70%

{"；".join(record.result.warnings)}
"""
            )
    with action_column:
        if st.button(
            "删除",
            key=f"delete_history_{record.record_id}",
            width="stretch",
        ):
            history_repository.delete(record.record_id)
            st.success(f"记录 #{record.record_id} 已删除。")
            st.rerun()

st.divider()
st.markdown("### 全部清空")
st.caption("全部清空只影响测算历史，不会删除任何政策原文或测算规则。")
st.checkbox(
    clear_confirmation_label,
    value=False,
    key="confirm_clear",
)
if st.button("清空全部历史", type="secondary", key="clear_history"):
    if not st.session_state["confirm_clear"]:
        st.warning("请先勾选确认，再清空全部历史。")
    else:
        history_repository.clear()
        st.success("全部测算历史已清空，政策库保持不变。")
        st.rerun()

st.markdown("[返回报销测算](2_报销测算)")

st.info(
    "免责声明：官方规则结果优先；官方参数不足时，页面会标注“条件不足”"
    "并提供“课程演示粗估”。粗估中的 40% 和 70% 不是官方政策参数，"
    "历史记录不能作为后续医保结算或报销依据。"
)
