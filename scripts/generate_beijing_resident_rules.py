"""生成北京城乡居民医保住院规则矩阵。

金额和比例只来自 ``beijing-resident-benefits-2017`` 官方政策摘录。
学生儿童原文未明确第二次及以后住院起付标准减半，因此只生成首次住院规则。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

DOCUMENT_ID = "beijing-resident-benefits-2017"
SETTLEMENT_DOCUMENT_ID = "beijing-ybj-2022-41"
CHECKED_AT = date(2026, 12, 6).isoformat()

DEDUCTIBLES = {
    "resident_adult": {
        "initial": {
            "primary": 30000,
            "secondary": 80000,
            "tertiary": 130000,
        },
        "subsequent": {
            "primary": 15000,
            "secondary": 40000,
            "tertiary": 65000,
        },
    },
    "resident_student": {
        "initial": {
            "primary": 15000,
            "secondary": 40000,
            "tertiary": 65000,
        },
    },
    "resident_child": {
        "initial": {
            "primary": 15000,
            "secondary": 40000,
            "tertiary": 65000,
        },
    },
}

RATES = {
    "primary": "0.80",
    "secondary": "0.78",
    "tertiary": "0.75",
}

TREATMENT_SCOPES = ("within_province", "cross_province")
ANNUAL_LIMIT_FEN = 20000000


def build_rule(
    person_category: str,
    hospital_level: str,
    hospitalization_group: str,
    treatment_scope: str,
) -> dict[str, object]:
    sequence_min = 1
    sequence_max = 1 if hospitalization_group == "initial" else None
    rule_slug = (
        f"beijing-resident-{person_category.removeprefix('resident_')}-"
        f"{hospital_level}-{hospitalization_group}-"
        f"{treatment_scope.replace('_', '-')}"
    )
    evidence: list[dict[str, object]] = [
        {
            "evidence_id": "deductible",
            "document_id": DOCUMENT_ID,
            "anchor": "beijing-resident-benefits",
            "supports": ["deductible_fen"],
            "quoted_text": (
                "在一个医疗保险年度内，城乡老年人、劳动年龄内居民医保首次住院的"
                "起付标准为：一级及以下定点医疗机构300元、二级定点医疗机构800元、"
                "三级定点医疗机构1300元，第二次及以后住院按首次住院起付标准的50%"
                "确定；学生儿童住院的起付标准为：一级及以下定点医疗机构150元、"
                "二级定点医疗机构400元、三级定点医疗机构650元。"
            ),
            "derivation": (
                f"按原文选取{person_category}在{hospital_level}医院的"
                f"{hospitalization_group}住院起付标准，金额换算为整数分。"
            ),
            "checked_by": "B",
            "checked_at": CHECKED_AT,
        },
        {
            "evidence_id": "rate",
            "document_id": DOCUMENT_ID,
            "anchor": "beijing-resident-benefits",
            "supports": ["payment_tiers[0].rate"],
            "quoted_text": (
                "起付标准以上部分由城乡居民医保基金按比例支付，支付比例为："
                "一级及以下定点医疗机构80%、二级定点医疗机构78%、"
                "三级定点医疗机构75%，累计最高支付数额为20万元。"
            ),
            "derivation": (
                f"选取{hospital_level}医院对应的城乡居民医保基金支付比例，"
                "保留原文精度。"
            ),
            "checked_by": "B",
            "checked_at": CHECKED_AT,
        },
        {
            "evidence_id": "annual-limit",
            "document_id": DOCUMENT_ID,
            "anchor": "beijing-resident-benefits",
            "supports": ["annual_limit_fen", "annual_limit_scope"],
            "quoted_text": "累计最高支付数额为20万元。",
            "derivation": (
                "原文金额20万元换算为20000000分；原文“累计最高支付数额”"
                "说明该限额是城乡居民医保基金累计口径，并非住院单次限额。"
            ),
            "checked_by": "B",
            "checked_at": CHECKED_AT,
        },
    ]
    if treatment_scope == "cross_province":
        evidence.append(
            {
                "evidence_id": "cross-province-payment-policy",
                "document_id": SETTLEMENT_DOCUMENT_ID,
                "anchor": "beijing-payment-policy",
                "supports": ["treatment_scope"],
                "quoted_text": (
                    "执行参保地规定的基本医疗保险基金起付标准、支付比例、"
                    "最高支付限额、门诊慢特病病种范围等有关政策。"
                ),
                "derivation": (
                    "北京跨省异地就医直接结算按参保地待遇政策执行，因此沿用"
                    "北京市城乡居民医保同级医院起付标准和支付比例。"
                ),
                "checked_by": "B",
                "checked_at": CHECKED_AT,
            }
        )

    return {
        "id": rule_slug,
        "source_document_id": DOCUMENT_ID,
        "source_anchor": "beijing-resident-benefits",
        "region_code": "110000",
        "insurance_type": "resident",
        "person_category": person_category,
        "filing_scenario": "long_term",
        "treatment_scope": treatment_scope,
        "hospital_level": hospital_level,
        "hospitalization_sequence_min": sequence_min,
        "hospitalization_sequence_max": sequence_max,
        "deductible_fen": DEDUCTIBLES[person_category][hospitalization_group][
            hospital_level
        ],
        "pre_fund_self_pay_rate": None,
        "rate_adjustment_points": "0",
        "payment_tiers": [
            {
                "lower_fen": 0,
                "upper_fen": None,
                "rate": RATES[hospital_level],
                "label": "起付标准以上",
                "evidence_ids": ["rate"],
            }
        ],
        "annual_limit_fen": ANNUAL_LIMIT_FEN,
        "annual_limit_scope": "城乡居民医保基金累计最高支付数额",
        "calculation_component": "城乡居民医保基金",
        "evidence": evidence,
        "required_inputs": [
            "total_cost_fen",
            "full_self_pay_fen",
            "partial_first_self_pay_fen",
        ],
        "annual_cap_fen": None,
        "effective_from": (
            "2023-01-01"
            if treatment_scope == "cross_province"
            else "2018-01-01"
        ),
        "effective_to": None,
        "version": "1.0.0",
        "notes": (
            "学生儿童只配置原文明确规定的首次住院标准；家庭病床、特殊人群"
            "医疗救助、第三方责任等情形未纳入自动测算。"
        ),
    }


def main() -> None:
    rules = [
        build_rule(
            person_category,
            hospital_level,
            hospitalization_group,
            treatment_scope,
        )
        for person_category, sequence_groups in DEDUCTIBLES.items()
        for hospitalization_group in sequence_groups
        for hospital_level in DEDUCTIBLES[person_category][hospitalization_group]
        for treatment_scope in TREATMENT_SCOPES
    ]
    if len(rules) != 24:
        raise RuntimeError(f"北京居民规则应为 24 条，实际生成 {len(rules)} 条")
    output_path = Path("data/rules/beijing_resident_hospital.json")
    output_path.write_text(
        json.dumps(rules, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
