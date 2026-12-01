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
- **报销测算：** 按参保地、就医地、备案类型和医院等级匹配演示规则。
- **测算记录：** 在本机保存匿名结果，便于复盘，不收集姓名或身份证号。

系统展示中文分词、BM25 检索、TF-IDF 与逻辑回归分类、Pydantic 数据校验、
SQLite 数据管理和整数分值测算。模型只帮助识别问题类型，不参与报销金额计算。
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
            "fictional_demo": "虚构演示（非真实政策）",
            "official": "已登记来源的官方政策正文",
            "mixed": "官方政策正文 + 虚构演示测算规则",
        }[package.source_kind]
        st.markdown(
            f"""
### 内置政策包

| 项目 | 当前值 |
|---|---|
| 政策包名称 | {package.name} |
| 数据更新时间 | {package.data_updated_at.isoformat()} |
| 覆盖地区 | {", ".join(package.regions)} |
| 数据版本 | {package.version} |
| 数据性质 | {nature} |

{package.description}
"""
        )

st.markdown(
    """
### 课程演示提示

本项目按用途分层展示数据：

- 北京、浙江条目摘录医保部门公开政策正文，保留发布日期、文号和官方原文链接，供课程检索与溯源。
- `DEMO-A`、`DEMO-B` 以及报销测算中的全部金额、比例和规则均为虚构演示数据。
- 页面中的金额是“按虚构规则估算”，不是北京、浙江的真实待遇，也不是医保部门的正式核定结论。
"""
)
