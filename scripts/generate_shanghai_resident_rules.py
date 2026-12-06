"""生成上海城乡居民医保住院规则矩阵。

金额、年龄分档和比例只来自 ``shanghai-resident-benefits-2025``。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

DOCUMENT_ID = "shanghai-resident-benefits-2025"
CHECKED_AT = date(2026, 12, 6).isoformat()

DEDUCTIBLES = {
    "primary": 5000,
    "secondary": 10000,
    "tertiary": 30000,
}

RATES = {
    "under_60": {
        "primary": "0.80",
        "secondary": "0.75",
        "tertiary": "0.60",
    },
    "over_60": {
        "primary": "0.90",
        "secondary": "0.80",
        "tertiary": "0.70",
    },
}
TREATMENT_SCOPES = ("within_province", "cross_province")


def build_rule(
    person_category: str,
    hospital_level: str,
    treatment_scope: str,
    *,
    age_min: int | None,
    age_max: int | None,
    rate_group: str,
) -> dict[str, object]:
    age_slug = ""
    if person_category == "resident_adult":
        age_slug = "-60plus" if age_min == 60 else "-under60"
    rule_slug = (
        f"shanghai-resident-{person_category.removeprefix('resident_')}"
        f"{age_slug}-{hospital_level}-"
        f"{treatment_scope.replace('_', '-')}"
    )
    rate_anchor = (
        "shanghai-resident-rate-over-60"
        if rate_group == "over_60"
        else "shanghai-resident-rate-under-60"
    )
    rate_quote = (
        "60周岁及以上人员、重残人员，在社区卫生服务中心或者一级医疗机构"
        "住院的支付90%；二级支付80%；三级支付70%。"
        if rate_group == "over_60"
        else (
            "60周岁以下人员，在社区卫生服务中心或者一级医疗机构住院的支付80%；"
            "二级支付75%；三级支付60%。"
        )
    )
    return {
        "id": rule_slug,
        "source_document_id": DOCUMENT_ID,
        "source_anchor": "shanghai-resident-deductible",
        "region_code": "310000",
        "insurance_type": "resident",
        "person_category": person_category,
        "filing_scenario": "long_term",
        "treatment_scope": treatment_scope,
        "hospital_level": hospital_level,
        "hospitalization_sequence_min": 1,
        "hospitalization_sequence_max": None,
        "deductible_fen": DEDUCTIBLES[hospital_level],
        "pre_fund_self_pay_rate": None,
        "rate_adjustment_points": "0",
        "payment_tiers": [
            {
                "lower_fen": 0,
                "upper_fen": None,
                "rate": RATES[rate_group][hospital_level],
                "label": "起付标准以上",
                "evidence_ids": ["rate"],
            }
        ],
        "annual_limit_fen": None,
        "annual_limit_scope": None,
        "calculation_component": "城乡居民基本医疗保险基金",
        "age_min": age_min,
        "age_max": age_max,
        "evidence": [
            {
                "evidence_id": "deductible",
                "document_id": DOCUMENT_ID,
                "anchor": "shanghai-resident-deductible",
                "supports": ["deductible_fen"],
                "quoted_text": (
                    "社区卫生服务中心或者一级医疗机构住院的为50元；"
                    "二级医疗机构住院的为100元；三级医疗机构住院的为300元。"
                ),
                "derivation": (
                    f"选取{hospital_level}医院住院起付线，原文金额换算为整数分。"
                ),
                "checked_by": "B",
                "checked_at": CHECKED_AT,
            },
            {
                "evidence_id": "rate",
                "document_id": DOCUMENT_ID,
                "anchor": rate_anchor,
                "supports": ["payment_tiers[0].rate"],
                "quoted_text": rate_quote,
                "derivation": (
                    f"选取{rate_group}年龄组在{hospital_level}医院的"
                    "城乡居民医保住院支付比例。"
                ),
                "checked_by": "B",
                "checked_at": CHECKED_AT,
            },
        ],
        "required_inputs": [
            "total_cost_fen",
            "full_self_pay_fen",
            "partial_first_self_pay_fen",
        ],
        "annual_cap_fen": None,
        "effective_from": "2026-01-01",
        "effective_to": "2031-01-01",
        "version": "1.0.0",
        "notes": (
            "学生儿童使用60周岁以下人员比例；成人按年龄分档。"
            "重残人员特殊身份、门诊、大病保险和医疗救助未纳入自动测算。"
        ),
    }


def main() -> None:
    rules: list[dict[str, object]] = []
    for hospital_level in DEDUCTIBLES:
        for treatment_scope in TREATMENT_SCOPES:
            rules.extend(
                [
                    build_rule(
                        "resident_adult",
                        hospital_level,
                        treatment_scope,
                        age_min=0,
                        age_max=59,
                        rate_group="under_60",
                    ),
                    build_rule(
                        "resident_adult",
                        hospital_level,
                        treatment_scope,
                        age_min=60,
                        age_max=None,
                        rate_group="over_60",
                    ),
                ]
            )
            for person_category in ("resident_student", "resident_child"):
                rules.append(
                    build_rule(
                        person_category,
                        hospital_level,
                        treatment_scope,
                        age_min=None,
                        age_max=None,
                        rate_group="under_60",
                    )
                )

    if len(rules) != 24:
        raise RuntimeError(f"上海居民规则应为 24 条，实际生成 {len(rules)} 条")
    output_path = Path("data/rules/shanghai_resident_hospital.json")
    output_path.write_text(
        json.dumps(rules, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
