"""生成天津城乡居民医保住院规则矩阵。

金额和比例只来自 ``tianjin-resident-benefits-2025`` 官方政策摘录；
跨省规则同时引用天津异地就医结算政策。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

DOCUMENT_ID = "tianjin-resident-benefits-2025"
SETTLEMENT_DOCUMENT_ID = "tianjin-ybj-2022-5"
CHECKED_AT = date(2026, 12, 6).isoformat()

DEDUCTIBLES = {
    "initial": 50000,
    "subsequent": 0,
}

HIGH_RATES = {
    "primary": "0.85",
    "secondary": "0.80",
    "tertiary": "0.75",
}
LOW_RATES = {
    "primary": "0.75",
    "secondary": "0.70",
    "tertiary": "0.65",
}
TREATMENT_SCOPES = ("within_province", "cross_province")


def build_rule(
    person_category: str,
    hospital_level: str,
    hospitalization_group: str,
    treatment_scope: str,
    *,
    contribution_tier: str | None,
    rate: str,
    student_benefit: bool = False,
) -> dict[str, object]:
    tier_slug = f"-{contribution_tier}" if contribution_tier else ""
    rule_slug = (
        f"tianjin-resident-{person_category.removeprefix('resident_')}"
        f"{tier_slug}-{hospital_level}-{hospitalization_group}-"
        f"{treatment_scope.replace('_', '-')}"
    )
    evidence: list[dict[str, object]] = [
        {
            "evidence_id": "deductible",
            "document_id": DOCUMENT_ID,
            "anchor": "tianjin-resident-deductible",
            "supports": ["deductible_fen"],
            "quoted_text": (
                "一、二、三级医院统一为500元；一个年度内住院治疗2次以上的，"
                "从第二次住院治疗起，不再设置起付线。"
            ),
            "derivation": (
                f"首次住院取500元并换算为50000分；第二次及以后按原文取0分。"
                f"本规则对应{hospitalization_group}住院。"
            ),
            "checked_by": "B",
            "checked_at": CHECKED_AT,
        },
        {
            "evidence_id": "rate",
            "document_id": DOCUMENT_ID,
            "anchor": "tianjin-resident-payment-rates",
            "supports": ["payment_tiers[0].rate"],
            "quoted_text": (
                "一级医院85% 75%，二级医院80% 70%，三级医院75% 65%"
            ),
            "derivation": (
                f"选取{hospital_level}医院对应比例；本期规则采用"
                f"{contribution_tier or '学生儿童享受的高档待遇'}，保留原文精度。"
            ),
            "checked_by": "B",
            "checked_at": CHECKED_AT,
        },
        {
            "evidence_id": "annual-limit",
            "document_id": DOCUMENT_ID,
            "anchor": "tianjin-resident-annual-limit",
            "supports": ["annual_limit_fen", "annual_limit_scope"],
            "quoted_text": "封顶线25万元（一个年度内）",
            "derivation": (
                "25万元换算为25000000分；原文限定为一个年度内，"
                "作为城乡居民基本医疗保险住院基金年度封顶线。"
            ),
            "checked_by": "B",
            "checked_at": CHECKED_AT,
        },
    ]
    if student_benefit:
        evidence.append(
            {
                "evidence_id": "student-high-tier",
                "document_id": DOCUMENT_ID,
                "anchor": "tianjin-resident-student-benefit",
                "supports": ["person_category"],
                "quoted_text": (
                    "各级各类在校学生、未成年居民、新生儿按照低档个人缴费标准缴费，"
                    "享受高档缴费报销待遇。"
                ),
                "derivation": (
                    "学生和儿童不限制顾客输入的缴费档次，直接采用高档缴费比例。"
                ),
                "checked_by": "B",
                "checked_at": CHECKED_AT,
            }
        )
    if treatment_scope == "cross_province":
        evidence.append(
            {
                "evidence_id": "cross-province-policy",
                "document_id": SETTLEMENT_DOCUMENT_ID,
                "anchor": "tianjin-payment-policy",
                "supports": ["treatment_scope"],
                "quoted_text": (
                    "执行参保地规定的基本医疗保险基金起付标准、支付比例、"
                    "最高支付限额、门诊慢特病病种范围等有关政策。"
                ),
                "derivation": (
                    "天津跨省异地就医执行参保地待遇政策，因此沿用本次核验的"
                    "天津市城乡居民医保住院起付线、比例和年度封顶线。"
                ),
                "checked_by": "B",
                "checked_at": CHECKED_AT,
            }
        )

    return {
        "id": rule_slug,
        "source_document_id": DOCUMENT_ID,
        "source_anchor": "tianjin-resident-deductible",
        "region_code": "120000",
        "insurance_type": "resident",
        "person_category": person_category,
        "filing_scenario": "long_term",
        "treatment_scope": treatment_scope,
        "hospital_level": hospital_level,
        "hospitalization_sequence_min": 1,
        "hospitalization_sequence_max": (
            1 if hospitalization_group == "initial" else None
        ),
        "deductible_fen": DEDUCTIBLES[hospitalization_group],
        "pre_fund_self_pay_rate": None,
        "rate_adjustment_points": "0",
        "payment_tiers": [
            {
                "lower_fen": 0,
                "upper_fen": None,
                "rate": rate,
                "label": "起付标准以上",
                "evidence_ids": ["rate"],
            }
        ],
        "annual_limit_fen": 25000000,
        "annual_limit_scope": "城乡居民基本医疗保险住院年度封顶线",
        "calculation_component": "城乡居民基本医疗保险基金",
        "age_min": 0 if person_category == "resident_adult" else None,
        "age_max": None,
        "contribution_tier": contribution_tier,
        "evidence": evidence,
        "required_inputs": [
            "total_cost_fen",
            "full_self_pay_fen",
            "partial_first_self_pay_fen",
        ],
        "annual_cap_fen": None,
        "effective_from": "2026-01-01",
        "effective_to": "2027-01-01",
        "version": "1.0.0",
        "notes": (
            "成人按缴费档次区分比例；学生儿童按官方规定享受高档待遇。"
            "转诊、未备案调整、大病保险、医疗救助等特殊情形未纳入自动测算。"
        ),
    }


def main() -> None:
    rules: list[dict[str, object]] = []
    for hospitalization_group in DEDUCTIBLES:
        for hospital_level in HIGH_RATES:
            for treatment_scope in TREATMENT_SCOPES:
                for contribution_tier, rate in (
                    ("high", HIGH_RATES[hospital_level]),
                    ("low", LOW_RATES[hospital_level]),
                ):
                    rules.append(
                        build_rule(
                            "resident_adult",
                            hospital_level,
                            hospitalization_group,
                            treatment_scope,
                            contribution_tier=contribution_tier,
                            rate=rate,
                        )
                    )
                for person_category in ("resident_student", "resident_child"):
                    rules.append(
                        build_rule(
                            person_category,
                            hospital_level,
                            hospitalization_group,
                            treatment_scope,
                            contribution_tier=None,
                            rate=HIGH_RATES[hospital_level],
                            student_benefit=True,
                        )
                    )

    if len(rules) != 48:
        raise RuntimeError(f"天津居民规则应为 48 条，实际生成 {len(rules)} 条")
    output_path = Path("data/rules/tianjin_resident_hospital.json")
    output_path.write_text(
        json.dumps(rules, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
