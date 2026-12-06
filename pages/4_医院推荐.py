"""按所在地、病情与科室展示可追溯的医院候选。"""

# Streamlit 从项目根目录执行页面脚本，因此先补充 src 搜索路径再导入业务模块。
# ruff: noqa: E402

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import streamlit as st

from medical_insurance.config import DEFAULT_POLICIES_DIR, DEMO_DISCLAIMER
from medical_insurance.models import RegionLevel
from medical_insurance.recommendation import (
    RecommendationRequest,
    RecommendationResponse,
)
from medical_insurance.regions import RegionCatalog
from medical_insurance.ui.evidence_cards import (
    render_fallback_hospital_card,
    render_hospital_card,
)
from medical_insurance.ui.runtime import RuntimeUnavailable, get_runtime

CATALOG_DIR = DEFAULT_POLICIES_DIR.parent / "catalog"


def _clear_condition() -> None:
    st.session_state["condition_text"] = ""
    st.session_state.pop("recommendation_response", None)
    st.session_state.pop("recommendation_city_code", None)


def _reset_response() -> None:
    st.session_state.pop("recommendation_response", None)
    st.session_state.pop("recommendation_city_code", None)


def _department_options() -> dict[str, dict[str, str]]:
    payload = json.loads(
        (CATALOG_DIR / "symptom_department_map.json").read_text(encoding="utf-8")
    )
    return {
        department["label"]: {
            "code": department["code"],
            "label": department["label"],
        }
        for department in payload["departments"]
    }


def _recommendable_city_codes() -> set[str]:
    payload = json.loads(
        (CATALOG_DIR / "coverage.json").read_text(encoding="utf-8")
    )
    return {
        item["region_code"]
        for item in payload["regions"]
        if item.get("hospital_status") == "recommendable"
    }


def _city_hierarchy(
    regions: RegionCatalog,
) -> tuple[dict[str, str], dict[str, list[object]]]:
    evidence_codes = _recommendable_city_codes()
    province_names: dict[str, str] = {}
    cities_by_province: dict[str, list[object]] = {}
    for region in regions.all():
        if region.code not in evidence_codes:
            continue
        if region.level is RegionLevel.province:
            province = region
        else:
            assert region.parent_code is not None
            province = regions.get(region.parent_code)
        province_names[province.code] = province.name
        cities_by_province.setdefault(province.code, []).append(region)
    for cities in cities_by_province.values():
        cities.sort(key=lambda item: (item.name, item.code))
    return province_names, cities_by_province


st.set_page_config(
    page_title="医院推荐 · 异地就医课程演示",
    page_icon="🏥",
    layout="wide",
)
st.title("医院推荐")
st.warning(DEMO_DISCLAIMER)
st.caption(
    "本页只根据公开医院资质、科室医生资料和可核验评价展示候选，"
    "不提供诊断或治疗建议。病情文字只保留在当前会话。"
)

try:
    runtime = get_runtime()
except RuntimeUnavailable as exc:
    st.error(str(exc))
    st.stop()

if runtime.hospital_recommender is None:
    st.error(runtime.hospital_error or "医院推荐服务当前不可用。")
    st.stop()

try:
    region_catalog = RegionCatalog.from_file(CATALOG_DIR / "regions.json")
    province_names, cities_by_province = _city_hierarchy(region_catalog)
    departments = _department_options()
except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
    st.error("地区或科室目录加载失败，医院推荐暂时不可用。")
    st.caption(f"数据检查信息：{type(exc).__name__}")
    st.stop()

if not province_names:
    st.info("暂无已核验医院资料。")
    st.stop()

st.session_state.setdefault("condition_text", "")

province_options = [province_names[code] for code in province_names]
default_province_index = (
    province_options.index("北京市") if "北京市" in province_options else 0
)
province_name = st.selectbox(
    "省/直辖市",
    province_options,
    index=default_province_index,
    key="hospital_province_code",
    on_change=_reset_response,
)
province_code = next(
    code for code, name in province_names.items() if name == province_name
)
city_options = [city.name for city in cities_by_province[province_code]]
city_name = st.selectbox(
    "所在地",
    city_options,
    key="city_code",
    on_change=_reset_response,
)
city = next(
    city
    for city in cities_by_province[province_code]
    if city.name == city_name
)
direct_count, department_count = (
    runtime.hospital_recommender.direct_department_coverage(
        city.code,
        [item["code"] for item in departments.values()],
        date.today(),
    )
)
coverage_percent = round(direct_count / department_count * 100)
st.caption(
    f"当前城市直接匹配 {direct_count}/{department_count} 个科室"
    f"（{coverage_percent}%）"
)

st.text_area(
    "描述病情、症状或希望就诊的科室",
    key="condition_text",
    height=120,
    placeholder="例如：最近胸闷心慌，希望了解所在地有哪些相关医院。",
    on_change=_reset_response,
)

department_names = ["自动识别", *departments]
department_choice = st.selectbox(
    "科室（无法自动判断时可手动选择）",
    department_names,
    key="department_code",
    on_change=_reset_response,
)

action_left, action_right = st.columns([1, 1])
with action_left:
    recommend_clicked = st.button(
        "获取医院推荐",
        type="primary",
        width="stretch",
        key="recommend",
    )
with action_right:
    st.button(
        "清空病情",
        width="stretch",
        key="clear_condition",
        on_click=_clear_condition,
    )

response: RecommendationResponse | None = st.session_state.get(
    "recommendation_response"
)
if st.session_state.get("recommendation_city_code") != city.code:
    response = None

condition = st.session_state.get("condition_text", "").strip()
manual_department = (
    None
    if department_choice == "自动识别"
    else departments[department_choice]["code"]
)
if recommend_clicked:
    if not condition:
        response = None
        st.warning("请先描述病情、症状或希望就诊的科室。")
    else:
        response = runtime.hospital_recommender.recommend(
            RecommendationRequest(
                city_code=city.code,
                description=condition,
                department_code=manual_department,
                as_of=date.today(),
            )
        )
        st.session_state["recommendation_response"] = response
        st.session_state["recommendation_city_code"] = city.code

if response is None:
    st.markdown("### 使用说明")
    st.markdown(
        "- 先选择省/直辖市和所在地。\n"
        "- 用自然语言描述症状；系统只在本机映射科室。\n"
        "- 如果涉及多个科室或无法判断，请手动选择科室后重试。\n"
        "- 急危重症提示优先于普通排序。"
    )
    st.stop()

if response.status == "emergency_redirect":
    st.error(response.message)
    st.markdown(
        f"**系统已停止普通医院排序。** {response.message}"
    )
    if response.emergency.matched_terms:
        st.caption("触发安全提示的词：" + "、".join(response.emergency.matched_terms))
    show_emergency = st.button(
        "查看有急诊科的医院",
        key="show_emergency_hospitals",
    )
    if show_emergency:
        response = runtime.hospital_recommender.recommend(
            RecommendationRequest(
                city_code=city.code,
                description=condition,
                department_code=manual_department,
                show_emergency_hospitals=True,
                as_of=date.today(),
            )
        )
        st.session_state["recommendation_response"] = response

    if response.emergency_hospitals:
        st.markdown("### 已核验且标记有急诊科的医院")
        for hospital in response.emergency_hospitals:
            st.markdown(
                f"- **{hospital.name}** · {hospital.hospital_level.value} · "
                f"{hospital.address} · [医院官网]({hospital.official_site_url})"
            )
    elif show_emergency:
        st.info("当前所在地暂无已核验且标记有急诊科的医院资料。")
    st.caption("急诊判断不能替代医生诊断；出现危急症状请优先使用急救服务。")
    st.stop()

if response.status == "department_required":
    st.warning(response.message)
    if response.mapping.labels:
        st.markdown(
            "病情可能涉及：" + "、".join(response.mapping.labels)
            + "。请在上方“科室”中明确选择，然后再次获取推荐。"
        )
    st.stop()

if response.status == "same_city_fallback":
    department_label = next(
        (
            item["label"]
            for item in departments.values()
            if item["code"] == response.selected_department
        ),
        response.selected_department or "已选科室",
    )
    st.warning("该科室的医生匹配尚未核验。")
    st.markdown(f"### 同城医院候选 · {department_label}")
    for hospital in response.fallback_hospitals:
        render_fallback_hospital_card(hospital, department_label)
    st.markdown("这些医院不是按该科室质量排序，也不能替代分诊。")
    st.stop()

if response.status in {
    "no_hospital_evidence",
    "no_comparable_hospital",
}:
    st.info(response.message)
    st.markdown("**暂无可靠排序。** 系统不会改用外地未核验医院。")
    st.stop()

if response.status == "ranked":
    department_label = next(
        (
            item["label"]
            for item in departments.values()
            if item["code"] == response.selected_department
        ),
        response.selected_department or "已选科室",
    )
    st.markdown(f"### 科室匹配：{department_label}")
    if response.mapping.matched_terms:
        st.caption("本地匹配词：" + "、".join(response.mapping.matched_terms))
    st.markdown(
        "以下按官方资质、医生匹配与患者评价分开展示。"
        "得分只用于同一城市、同一科室内的课程演示比较。"
    )
    for rank, recommendation in enumerate(response.hospitals, start=1):
        render_hospital_card(
            rank,
            recommendation,
            response.selected_department or "",
        )
    st.caption(
        "患者评价不足 20 条时标记为“证据不足”，不会用默认分补齐。"
        "医院信息可能变动，就诊前请以医院官方发布为准。"
    )
