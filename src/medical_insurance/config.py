"""项目级常量与默认路径。"""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_POLICIES_DIR = PROJECT_ROOT / "data" / "policies"
DEFAULT_RULES_DIR = PROJECT_ROOT / "data" / "rules"
DEFAULT_DB_PATH = Path(
    os.environ.get(
        "MEDICAL_INSURANCE_DB_PATH",
        PROJECT_ROOT / "data" / "demo.db",
    )
)
DEFAULT_MODEL_PATH = PROJECT_ROOT / "models" / "intent_classifier.joblib"

RANDOM_STATE = 42
MIN_INTENT_CONFIDENCE = 0.55
INTENT_BOOST = 1.15

DEMO_DISCLAIMER = (
    "本项目为课程演示：北京、浙江条目摘录官方公开政策供检索溯源；"
    "报销测算仅使用明确标注的虚构演示规则，不代表真实地区待遇或医保部门正式核定。"
)

POLICY_TYPE_LABELS = {
    "filing": "备案",
    "benefits": "待遇",
    "settlement": "结算",
    "directory": "目录",
    "emergency": "急诊抢救",
    "other": "其他",
}

