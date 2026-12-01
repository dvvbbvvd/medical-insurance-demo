"""中文文本规范化、领域同义词与分词。"""

from __future__ import annotations

import logging
import re
import unicodedata

import jieba

jieba.setLogLevel(logging.WARNING)

_PUNCTUATION_PATTERN = re.compile(
    r"[\s\u3000，。！？；：、,.!?;:()（）【】\[\]{}<>《》“”‘’\"']+"
)
_TOKEN_PATTERN = re.compile(r"[\w\u4e00-\u9fff]")

_SYNONYMS = {
    "起付标准": "起付线",
    "门槛费": "起付线",
    "最高支付限额": "年度限额",
    "最高支付": "年度限额",
    "封顶线": "年度限额",
    "报销比例": "支付比例",
    "备案登记": "异地备案",
    "报销": "支付",
}

_STOPWORDS = {
    "的",
    "了",
    "和",
    "与",
    "是",
    "在",
    "吗",
    "呢",
    "怎么",
    "如何",
    "什么",
    "可以",
}

for _domain_term in {
    "起付线",
    "年度限额",
    "支付比例",
    "异地备案",
    "直接结算",
    "医保目录",
}:
    jieba.add_word(_domain_term)


def normalize_text(text: str) -> str:
    """统一全半角与大小写，并去除空白和标点。"""

    normalized = unicodedata.normalize("NFKC", text).lower()
    return _PUNCTUATION_PATTERN.sub("", normalized).strip()


def _canonicalize(text: str) -> str:
    """按最长词优先替换领域同义词。"""

    canonical = text
    for synonym in sorted(_SYNONYMS, key=len, reverse=True):
        canonical = canonical.replace(synonym, _SYNONYMS[synonym])
    return canonical


def tokenize(text: str) -> list[str]:
    """用同一规则处理查询和段落，保留中文、字母和数字。"""

    canonical = _canonicalize(normalize_text(text))
    return [
        token
        for token in jieba.lcut(canonical)
        if token not in _STOPWORDS and _TOKEN_PATTERN.search(token)
    ]
