"""异地就医医保政策解读、检索与报销测算系统首页。"""

# Streamlit 从项目根目录执行入口脚本，因此先补充 src 搜索路径再导入业务模块。
# ruff: noqa: E402

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import streamlit as st

from medical_insurance.config import DEMO_DISCLAIMER
from medical_insurance.ui.runtime import RuntimeUnavailable, get_runtime

st.set_page_config(
    page_title="异地就医医保政策解读与报销测算系统",
    page_icon="🏥",
    layout="wide",
)

st.title("异地就医医保政策解读、检索与报销测算系统")
st.caption("Python 课程大作业 · 离线演示版")
st.warning(DEMO_DISCLAIMER)

st.markdown(
    """
### 系统能做什么

- **政策检索：** 用自然语言查找备案、待遇、结算、目录和急诊政策。
- **报销测算：** 按参保城市、就医范围、备案类型和医院等级匹配已核验规则。
- **医院推荐：** 按所在地与病情整理同城候选医院，并展开官方资质、医生匹配和患者评价证据。
- **测算记录：** 按部署模式保存匿名结果，便于复盘，不收集姓名或身份证号。

系统展示中文分词、BM25 检索、TF-IDF 与逻辑回归分类、确定性科室映射、
Pydantic 数据校验、SQLite 数据管理和整数分值测算。分类模型只帮助识别政策问题类型；
医院推荐不提供诊断或治疗建议，病情原文只保留在当前会话。
政策可检索但完整金额规则存在缺口的地区会明确说明原因，不借用其他城市参数。
"""
)

try:
    runtime = get_runtime()
    package = runtime.repository.get_package_info()
except RuntimeUnavailable as exc:
    st.error(str(exc))
else:
    if package is None:
        st.warning("当前政策库为空，请先在项目目录导入演示政策包。")
        st.code(
            r".\.venv\Scripts\python.exe scripts\import_policy_package.py --db data\demo.db",
            language="powershell",
        )
    else:
        nature = {
            "official": "已登记来源的官方政策正文",
        }[package.source_kind]
        regions = runtime.repository.list_regions()
        region_names = "、".join(region.name for region in regions)
        data_checked_at = (
            package.data_checked_at.isoformat()
            if package.data_checked_at is not None
            else "尚未记录"
        )
        st.markdown(
            f"""
### 内置政策包

| 项目 | 当前值 |
|---|---|
| 政策包名称 | {package.name} |
| 数据更新时间 | {package.data_updated_at.isoformat()} |
| 数据核验日期 | {data_checked_at} |
| 覆盖地区 | {len(regions)} 个地区：{region_names} |
| 数据版本 | {package.version} |
| 数据性质 | {nature} |

{package.description}
"""
        )

st.markdown(
    """
### 课程演示提示

本项目按用途分层展示数据：

- 四个直辖市，以及广东、江苏、黑龙江、陕西、浙江的条目均保留官方来源、文号和原文链接。
- 金额测算只在参保城市存在可逐项追溯的完整规则时开放；规则条件不足时展示具体缺口。
- 北京居民医保住院规则可计算；天津、上海居民医保住院规则可计算；
  广州职工医保住院规则可计算；杭州职工和居民医保住院规则可计算。
- 重庆、南京、哈尔滨、西安及上述城市未覆盖的险种继续展示“条件不足”，并列出缺失证据。
- 医院推荐只列出已有已核验证据的同城医院，评价不足 20 条时明确标记“证据不足”。
- 测算结果仅为课程演示下的估算，不代表最终结算结果或医保部门正式核定结论。
"""
)
