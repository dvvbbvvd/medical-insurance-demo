"""意图分类的固定标签顺序、中文名称和关键词规则。"""

from __future__ import annotations

from medical_insurance.models import IntentLabel

INTENT_LABEL_ORDER: tuple[IntentLabel, ...] = (
    IntentLabel.filing,
    IntentLabel.benefits,
    IntentLabel.settlement,
    IntentLabel.directory,
    IntentLabel.emergency,
    IntentLabel.other,
)

INTENT_LABELS_ZH: dict[IntentLabel, str] = {
    IntentLabel.filing: "备案",
    IntentLabel.benefits: "待遇",
    IntentLabel.settlement: "结算",
    IntentLabel.directory: "目录",
    IntentLabel.emergency: "急诊",
    IntentLabel.other: "其他",
}

BASELINE_TERMS: dict[IntentLabel, dict[str, int]] = {
    IntentLabel.filing: {
        "备案": 2,
        "登记": 1,
        "材料": 1,
        "转诊": 1,
        "备案地": 1,
        "备案类型": 1,
    },
    IntentLabel.benefits: {
        "起付线": 2,
        "起付标准": 2,
        "比例": 2,
        "封顶线": 2,
        "最高支付": 2,
        "报销多少": 1,
    },
    IntentLabel.settlement: {
        "直接结算": 2,
        "手工报销": 2,
        "发票": 1,
        "结算单": 1,
        "垫付": 1,
    },
    IntentLabel.directory: {
        "医保目录": 2,
        "诊疗项目": 2,
        "药品": 1,
        "耗材": 1,
        "甲类": 1,
        "乙类": 1,
    },
    IntentLabel.emergency: {
        "急诊": 2,
        "抢救": 2,
        "急救": 2,
        "突发": 1,
    },
    IntentLabel.other: {
        "问候": 1,
        "你好": 1,
        "您好": 1,
        "身份信息": 1,
        "身份证": 1,
        "加法": 1,
        "算一下": 1,
    },
}
