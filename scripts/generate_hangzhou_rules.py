"""生成杭州职工和居民医保住院规则矩阵。

金额和比例只来自 ``hangzhou-benefits-2025`` 官方政策摘录；
跨省规则同时引用浙江异地就医结算政策。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

DOCUMENT_ID = "hangzhou-benefits-2025"
SETTLEMENT_DOCUMENT_ID = "zhejiang-ybj-2022-17"
CHECKED_AT = date(2026, 12, 6).isoformat()

DEDUCTIBLES = {
    "tertiary": 80000,
    "other": 50000,
    "community": 30000,
}

EMPLOYEE_RATES = {
    "active_employee": {
        "tertiary": ("0.82", "0.88"),
        "other": ("0.84", "0.90"),
        "community": ("0.88", "0.92"),
    },
    "retired_employee": {
        "tertiary": ("0.86", "0.92"),
        "other": ("0.88", "0.94"),
        "community": ("0.92", "0.96"),
    },
}

RESIDENT_RATES = {
    "tertiary": "0.70",
    "other": "0.75",
    "community": "0.80",
}
TREATMENT_SCOPES = ("within_province", "cross_province")


def evidence(
    evidence_id: str,
    anchor: str,
    supports: list[str],
    quoted_text: str,
    derivation: str,
) -> dict[str, object]:
    return {
        "evidence_id": evidence_id,
        "document_id": DOCUMENT_ID,
        "anchor": anchor,
        "supports": supports,
        "quoted_text": quoted_text,
        "derivation": derivation,
        "checked_by": "B",
        "checked_at": CHECKED_AT,
    }


def cross_province_evidence() -> dict[str, object]:
    return {
        "evidence_id": "cross-province-policy",
        "document_id": SETTLEMENT_DOCUMENT_ID,
        "anchor": "zhejiang-payment-policy",
        "supports": ["treatment_scope"],
        "quoted_text": (
            "异地就医直接结算，执行就医地规定的基本医疗保险药品、"
            "医疗服务项目和医用耗材等支付范围及有关规定，"
            "执行参保地规定的基本医疗保险基金起付标准、支付比例、"
            "最高支付限额、门诊慢特病病种范围等有关政策。"
        ),
        "derivation": (
            "杭州跨省异地就医执行参保地待遇政策，因此沿用本次核验的"
            "杭州市住院起付标准、支付段比例和参与支付费用限额口径。"
        ),
        "checked_by": "B",
        "checked_at": CHECKED_AT,
    }


def base_rule(
    *,
    rule_slug: str,
    insurance_type: str,
    person_category: str,
    hospital_subtype: str,
    treatment_scope: str,
    payment_tiers: list[dict[str, object]],
    rule_evidence: list[dict[str, object]],
    notes: str,
) -> dict[str, object]:
    if treatment_scope == "cross_province":
        rule_evidence.append(cross_province_evidence())
    return {
        "id": rule_slug,
        "source_document_id": DOCUMENT_ID,
        "source_anchor": "hangzhou-hospital-deductible",
        "region_code": "330100",
        "insurance_type": insurance_type,
        "person_category": person_category,
        "filing_scenario": "long_term",
        "treatment_scope": treatment_scope,
        "hospital_level": "all",
        "hospital_subtype": hospital_subtype,
        "hospitalization_sequence_min": 1,
        "hospitalization_sequence_max": None,
        "deductible_fen": DEDUCTIBLES[hospital_subtype],
        "pre_fund_self_pay_rate": None,
        "rate_adjustment_points": "0",
        "payment_tiers": payment_tiers,
        "annual_limit_fen": None,
        "annual_limit_scope": None,
        "calculation_component": "基本医疗保险统筹基金",
        "evidence": rule_evidence,
        "required_inputs": [
            "total_cost_fen",
            "full_self_pay_fen",
            "partial_first_self_pay_fen",
        ],
        "annual_cap_fen": None,
        "effective_from": "2026-01-01",
        "effective_to": None,
        "version": "1.0.0",
        "notes": notes,
    }


def build_employee_rule(
    person_category: str,
    hospital_subtype: str,
    treatment_scope: str,
) -> dict[str, object]:
    first_rate, second_rate = EMPLOYEE_RATES[person_category][hospital_subtype]
    rule_slug = (
        f"hangzhou-employee-{person_category.replace('_employee', '')}-"
        f"{hospital_subtype}-{treatment_scope.replace('_', '-')}"
    )
    rate_quote = (
        "住院起付标准以上至4万元（含），三级在职82%，退休86%；"
        "其他在职84%，退休88%；社区在职88%，退休92%。"
        "4万元至40万元（含），三级在职88%，退休92%；"
        "其他在职90%，退休94%；社区在职92%，退休96%。"
    )
    return base_rule(
        rule_slug=rule_slug,
        insurance_type="employee",
        person_category=person_category,
        hospital_subtype=hospital_subtype,
        treatment_scope=treatment_scope,
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": 4000000,
                "rate": first_rate,
                "label": "起付标准以上至4万元",
                "evidence_ids": ["first-tier-rate"],
            },
            {
                "lower_fen": 4000000,
                "upper_fen": 40000000,
                "rate": second_rate,
                "label": "4万元至40万元",
                "evidence_ids": ["second-tier-rate"],
            },
        ],
        rule_evidence=[
            evidence(
                "deductible",
                "hangzhou-hospital-deductible",
                ["deductible_fen"],
                (
                    "三级医疗机构800元，其他医疗机构500元，"
                    "社区卫生服务机构300元"
                ),
                (
                    f"选取{hospital_subtype}医疗机构住院起付线，"
                    "原文金额换算为整数分。"
                ),
            ),
            evidence(
                "first-tier-rate",
                "hangzhou-employee-payment-rates",
                ["payment_tiers[0].rate"],
                rate_quote,
                (
                    f"选取{person_category}在{hospital_subtype}医疗机构"
                    "起付标准以上至4万元的比例。"
                ),
            ),
            evidence(
                "second-tier-rate",
                "hangzhou-employee-payment-rates",
                ["payment_tiers[1].rate"],
                rate_quote,
                (
                    f"选取{person_category}在{hospital_subtype}医疗机构"
                    "4万元至40万元的比例。"
                ),
            ),
        ],
        notes=(
            "职工住院按可支付费用连续分档计算；40万元是原文规定的"
            "参与支付费用分段上限，系统不把其等同于基金支付封顶金额。"
        ),
    )


def build_resident_rule(
    person_category: str,
    hospital_subtype: str,
    treatment_scope: str,
) -> dict[str, object]:
    rule_slug = (
        f"hangzhou-resident-{person_category.removeprefix('resident_')}-"
        f"{hospital_subtype}-{treatment_scope.replace('_', '-')}"
    )
    rate_quote = "居民统筹基金承担比例为：三级70%，其他75%，社区80%。"
    return base_rule(
        rule_slug=rule_slug,
        insurance_type="resident",
        person_category=person_category,
        hospital_subtype=hospital_subtype,
        treatment_scope=treatment_scope,
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": None,
                "rate": RESIDENT_RATES[hospital_subtype],
                "label": "起付标准以上",
                "evidence_ids": ["rate"],
            }
        ],
        rule_evidence=[
            evidence(
                "deductible",
                "hangzhou-hospital-deductible",
                ["deductible_fen"],
                (
                    "三级医疗机构800元，其他医疗机构500元，"
                    "社区卫生服务机构300元"
                ),
                (
                    f"选取{hospital_subtype}医疗机构住院起付线，"
                    "原文金额换算为整数分。"
                ),
            ),
            evidence(
                "rate",
                "hangzhou-resident-payment-rates",
                ["payment_tiers[0].rate"],
                rate_quote,
                (
                    f"选取{hospital_subtype}医疗机构对应的居民统筹基金"
                    "承担比例。"
                ),
            ),
        ],
        notes=(
            "居民医保不按成人、学生儿童区分比例；30万元是参与支付费用"
            "限额，不是基金实际支付封顶金额，未用于截断基金支付额。"
        ),
    )


def main() -> None:
    rules = [
        build_employee_rule(person_category, hospital_subtype, treatment_scope)
        for person_category in EMPLOYEE_RATES
        for hospital_subtype in DEDUCTIBLES
        for treatment_scope in TREATMENT_SCOPES
    ]
    rules.extend(
        build_resident_rule(person_category, hospital_subtype, treatment_scope)
        for person_category in (
            "resident_adult",
            "resident_student",
            "resident_child",
        )
        for hospital_subtype in DEDUCTIBLES
        for treatment_scope in TREATMENT_SCOPES
    )

    if len(rules) != 30:
        raise RuntimeError(f"杭州规则应为 30 条，实际生成 {len(rules)} 条")
    output_path = Path("data/rules/hangzhou_benefits_hospital.json")
    output_path.write_text(
        json.dumps(rules, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
