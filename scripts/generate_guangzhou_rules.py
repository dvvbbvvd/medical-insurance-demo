"""生成广州职工医保住院规则矩阵。

金额和比例只来自 `guangzhou-employee-benefits-2022` 官方政策摘录。
同一政策下，四个备案情形均按广州市同级医疗机构比例计算；仅未备案情形
降低10个百分点。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

DOCUMENT_ID = "guangzhou-employee-benefits-2022"
CHECKED_AT = date(2026, 12, 6).isoformat()

DEDUCTIBLES = {
    "primary": 25000,
    "secondary": 50000,
    "tertiary": 100000,
}

RATES = {
    "active_employee": {
        "primary": "0.90",
        "secondary": "0.85",
        "tertiary": "0.80",
    },
    "retired_employee": {
        "primary": "0.93",
        "secondary": "0.895",
        "tertiary": "0.86",
    },
}

FILING_SCENARIOS = ("long_term", "referral", "emergency", "unfiled")
TREATMENT_SCOPES = ("within_province", "cross_province")


def build_rule(
    person_category: str,
    hospital_level: str,
    filing_scenario: str,
    treatment_scope: str,
) -> dict[str, object]:
    rule_slug = (
        f"guangzhou-employee-{person_category.replace('_employee', '')}-"
        f"{hospital_level}-{filing_scenario.replace('_', '-')}-"
        f"{treatment_scope.replace('_', '-')}"
    )
    is_unfiled = filing_scenario == "unfiled"
    evidence: list[dict[str, object]] = [
        {
            "evidence_id": "deductible",
            "document_id": DOCUMENT_ID,
            "anchor": "guangzhou-deductible",
            "supports": ["deductible_fen"],
            "quoted_text": (
                "其他在一、二、三级定点医疗机构（以下简称医疗机构）住院的"
                "起付标准分别为250元、500元、1,000元"
            ),
            "derivation": (
                f"选取{hospital_level}医院对应起付线，原文金额换算为整数分。"
            ),
            "checked_by": "B",
            "checked_at": CHECKED_AT,
        },
        {
            "evidence_id": "rate",
            "document_id": DOCUMENT_ID,
            "anchor": "guangzhou-payment-rates",
            "supports": ["payment_tiers[0].rate"],
            "quoted_text": (
                "在职职工在一、二、三级医疗机构住院，统筹基金支付比例分别为"
                "90%、85%、80%；退休人员在一、二、三级医疗机构住院，"
                "统筹基金支付比例分别为93%、89.5%、86%。"
            ),
            "derivation": (
                f"选取{person_category}在{hospital_level}医院的统筹基金"
                "支付比例，保留原文精度。"
            ),
            "checked_by": "B",
            "checked_at": CHECKED_AT,
        },
    ]
    if is_unfiled:
        evidence.append(
            {
                "evidence_id": "rate-adjustment",
                "document_id": DOCUMENT_ID,
                "anchor": "guangzhou-unfiled-adjustment",
                "supports": ["rate_adjustment_points"],
                "quoted_text": (
                    "未按规定办理异地就医备案手续进行住院、门诊特定病种治疗"
                    "发生的基本医疗费用，统筹基金和补助金的支付比例降低10个百分点"
                ),
                "derivation": "原文“降低10个百分点”映射为-10。",
                "checked_by": "B",
                "checked_at": CHECKED_AT,
            }
        )

    return {
        "id": rule_slug,
        "source_document_id": DOCUMENT_ID,
        "source_anchor": "guangzhou-deductible",
        "region_code": "440100",
        "insurance_type": "employee",
        "person_category": person_category,
        "filing_scenario": filing_scenario,
        "treatment_scope": treatment_scope,
        "hospital_level": hospital_level,
        "deductible_fen": DEDUCTIBLES[hospital_level],
        "pre_fund_self_pay_rate": None,
        "rate_adjustment_points": "-10" if is_unfiled else "0",
        "payment_tiers": [
            {
                "lower_fen": 0,
                "upper_fen": None,
                "rate": RATES[person_category][hospital_level],
                "label": "起付标准以上",
                "evidence_ids": ["rate"],
            }
        ],
        "annual_limit_fen": None,
        "annual_limit_scope": None,
        "calculation_component": "基本医保统筹基金",
        "evidence": evidence,
        "required_inputs": [
            "total_cost_fen",
            "full_self_pay_fen",
            "partial_first_self_pay_fen",
        ],
        "annual_cap_fen": None,
        "effective_from": "2022-12-01",
        "effective_to": "2027-01-01",
        "version": "1.0.0",
        "notes": (
            "年度最高支付限额为动态工资倍数，未配置为固定金额；"
            "精神病专科或专区、连续住院重新计算起付线及其他特殊待遇"
            "未纳入自动测算。"
        ),
    }


def main() -> None:
    rules = [
        build_rule(
            person_category,
            hospital_level,
            filing_scenario,
            treatment_scope,
        )
        for person_category in RATES
        for hospital_level in DEDUCTIBLES
        for filing_scenario in FILING_SCENARIOS
        for treatment_scope in TREATMENT_SCOPES
    ]
    output_path = Path("data/rules/guangzhou_employee_hospital.json")
    output_path.write_text(
        json.dumps(rules, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
