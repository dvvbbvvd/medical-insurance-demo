"""页面使用的稳定中文和金额格式化函数。"""

from __future__ import annotations

import re

from medical_insurance.config import POLICY_TYPE_LABELS
from medical_insurance.models import IntentLabel, PolicyType


def format_fen(fen: int) -> str:
    """把整数分值格式化为人民币金额，不经过浮点数转换。"""

    sign = "-" if fen < 0 else ""
    yuan, remainder = divmod(abs(fen), 100)
    return f"{sign}¥{yuan:,}.{remainder:02d}"


def parse_yuan_to_fen(value: str) -> int:
    """把十进制人民币元文本无损转换为整数分。"""

    normalized = value.strip()
    if not normalized:
        raise ValueError("金额不能为空")
    if normalized.startswith("-"):
        raise ValueError("金额不能为负")
    if re.fullmatch(r"\d+\.\d{3,}", normalized):
        raise ValueError("金额最多保留两位小数")
    if re.fullmatch(r"\d+(?:\.\d{1,2})?", normalized) is None:
        raise ValueError("金额格式不正确")

    yuan_text, _, decimal_text = normalized.partition(".")
    return int(yuan_text) * 100 + int(decimal_text.ljust(2, "0") or "0")


def policy_type_zh(value: PolicyType | IntentLabel) -> str:
    """返回政策类型的固定中文名称。"""

    return POLICY_TYPE_LABELS[value.value]
