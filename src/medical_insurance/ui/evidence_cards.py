"""医院推荐证据卡，只展示可追溯的公开资料。"""

from __future__ import annotations

import streamlit as st

from medical_insurance.models import HospitalEvidence, HospitalScore
from medical_insurance.recommendation import HospitalRecommendation


def _point_text(value: int | float | None, maximum: int) -> str:
    if value is None:
        return f"证据不足（满分 {maximum} 分）"
    return f"{value:g} / {maximum} 分"


def _render_group(
    title: str,
    value: int | float | None,
    maximum: int,
    reasons: list[str],
) -> None:
    st.markdown(f"**{title}：** {_point_text(value, maximum)}")
    for reason in reasons:
        st.markdown(f"- {reason}")


def _matching_reasons(score: HospitalScore, title: str) -> list[str]:
    if title == "官方资质":
        keys = ("医院等级", "目标科室", "医院公开资料")
    elif title == "医生匹配":
        keys = ("医生", "没有当前有效", "目标科室医生")
    else:
        keys = ("评价", "患者评价")
    return [
        reason
        for reason in score.reasons
        if any(key in reason for key in keys)
    ]


def render_hospital_card(
    rank: int,
    recommendation: HospitalRecommendation,
    department_code: str,
) -> None:
    """渲染一家医院的可比得分、三维证据和原始来源。"""

    hospital = recommendation.hospital
    score = recommendation.score
    st.markdown(f"### {rank}. {hospital.name}")
    st.markdown(
        f"**当前可比得分：{score.total_or_comparable_points:g} / 100**  \n"
        "得分只在当前城市、当前科室的候选医院之间比较。"
    )
    st.caption(
        f"{hospital.hospital_level.value} · {hospital.address} · "
        f"资料核验日期 {hospital.checked_at.isoformat()}"
    )

    _render_group(
        "官方资质",
        score.official_points,
        45,
        _matching_reasons(score, "官方资质"),
    )
    _render_group(
        "医生匹配",
        score.doctor_points,
        30,
        _matching_reasons(score, "医生匹配"),
    )
    _render_group(
        "患者评价",
        score.review_points,
        25,
        _matching_reasons(score, "患者评价"),
    )

    with st.expander("查看原始证据", expanded=False):
        st.markdown(
            f"**医院官网：** [{hospital.name}]({hospital.official_site_url})  \n"
            f"{hospital.official_site_url}"
        )
        st.markdown("**医院等级与资质来源：**")
        for source in hospital.grade_sources:
            st.markdown(
                f"- [{source.title}]({source.url}) · {source.institution} · "
                f"核验 {source.checked_at.isoformat()}  \n  {source.url}"
            )

        matching_specialties = [
            specialty
            for specialty in hospital.specialties
            if specialty.department_code == department_code
        ]
        if matching_specialties:
            st.markdown("**重点专科来源：**")
            for specialty in matching_specialties:
                st.markdown(
                    f"- {specialty.department_name} · "
                    f"{specialty.designation.value} · "
                    f"[{specialty.source.title}]({specialty.source.url})  \n"
                    f"  {specialty.source.url}"
                )

        matching_doctors = [
            doctor
            for doctor in hospital.doctors
            if doctor.department_code == department_code
        ]
        if matching_doctors:
            st.markdown("**医生公开资料：**")
            for doctor in matching_doctors:
                st.markdown(
                    f"- {doctor.name} · {doctor.professional_title} · "
                    f"{doctor.specialty} · 核验 "
                    f"{doctor.source_checked_at.isoformat()} · "
                    f"[官方简介]({doctor.official_profile_url})  \n"
                    f"  {doctor.official_profile_url}"
                )

        if hospital.reviews:
            st.markdown("**患者评价来源：**")
            for review in hospital.reviews:
                st.markdown(
                    f"- {review.platform} · {review.rating}/{review.rating_scale} · "
                    f"{review.review_count} 条评价 · 收集 "
                    f"{review.collected_at.isoformat()} · "
                    f"[原始页面]({review.source_url})  \n"
                    f"  {review.source_url}"
                )
        else:
            st.caption("该医院当前没有达到页面展示条件的公开患者评价。")

    st.info("医院信息可能变动，就诊前请以医院官方发布为准。")


def render_fallback_hospital_card(
    hospital: HospitalEvidence,
    department_label: str,
) -> None:
    """渲染未评分兜底医院，不展示或生成科室质量得分。"""

    st.markdown(f"### {hospital.name}")
    st.markdown(
        f"**目标科室：** {department_label}  \n"
        f"**医院等级：** {hospital.hospital_level.value}  \n"
        f"**地址：** {hospital.address}  \n"
        f"**官网：** [{hospital.name}]({hospital.official_site_url})  \n"
        f"**资料核验日期：** {hospital.checked_at.isoformat()}"
    )
    st.markdown("**该科室的医生匹配尚未核验。**")


__all__ = ["render_fallback_hospital_card", "render_hospital_card"]
