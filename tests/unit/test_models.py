from decimal import Decimal

import pytest
from pydantic import ValidationError

from medical_insurance.models import (
    CalculationInput,
    PolicyDocument,
    PolicyRule,
    ReimbursementRange,
    RoughReimbursementEstimate,
)


def test_rule_accepts_optional_condition_and_secondary_layer(
    make_rule,
) -> None:
    rule = make_rule(
        age_min=60,
        age_max=None,
        evidence=[
            {
                "evidence_id": "deductible",
                "document_id": "shanghai-employee-2026",
                "anchor": "deductible",
                "supports": ["deductible_fen"],
                "quoted_text": "起付标准为1500元。",
                "derivation": "原文数值直接映射。",
                "checked_by": "A",
                "checked_at": "2026-12-06",
            },
            {
                "evidence_id": "secondary-rate",
                "document_id": "shanghai-employee-2026",
                "anchor": "supplementary-payment",
                "supports": [
                    "secondary_payments[0].lower_fen",
                    "secondary_payments[0].rate",
                ],
                "quoted_text": "统筹基金最高支付限额以上的部分，由附加基金支付80%。",
                "derivation": "原文限额与比例直接映射。",
                "checked_by": "A",
                "checked_at": "2026-12-06",
            }
        ],
        secondary_payments=[
            {
                "layer_id": "supplementary",
                "label": "统筹限额以上附加基金",
                "lower_fen": 67_000_000,
                "upper_fen": None,
                "rate": "0.80",
                "annual_limit_fen": None,
                "evidence_ids": ["secondary-rate"],
            }
        ],
    )
    assert rule.age_min == 60
    assert rule.secondary_payments[0].rate == Decimal("0.80")


def test_range_requires_candidate_results_and_consistent_bounds() -> None:
    with pytest.raises(ValueError, match="候选结果"):
        ReimbursementRange(
            candidate_results=[],
            fund_payment_min_fen=0,
            fund_payment_max_fen=0,
            personal_total_min_fen=0,
            personal_total_max_fen=0,
            missing_conditions=[],
            warnings=[],
        )


def test_calculation_input_rejects_negative_and_inconsistent_amounts() -> None:
    base = dict(
        insured_region_code="DEMO-A",
        treatment_region_code="DEMO-B",
        insurance_type="employee",
        person_category="active_employee",
        filing_type="long_term",
        hospital_level="secondary",
        settlement_date="2026-11-29",
        total_cost_fen=100,
        full_self_pay_fen=70,
        partial_first_self_pay_fen=40,
        remaining_cap_fen=None,
    )
    with pytest.raises(ValidationError):
        CalculationInput(**base)
    with pytest.raises(ValidationError):
        CalculationInput(**{**base, "full_self_pay_fen": -1})


def test_calculation_input_defaults_to_first_hospitalization() -> None:
    data = CalculationInput(
        insured_region_code="110000",
        treatment_region_code="440100",
        insurance_type="employee",
        person_category="active_employee",
        filing_type="long_term",
        hospital_level="secondary",
        settlement_date="2026-12-06",
        total_cost_fen=100,
        full_self_pay_fen=0,
        partial_first_self_pay_fen=0,
    )

    assert data.hospitalization_sequence == 1


def test_calculation_input_rejects_zero_hospitalization_sequence() -> None:
    with pytest.raises(ValidationError):
        CalculationInput(
            insured_region_code="110000",
            treatment_region_code="440100",
            insurance_type="employee",
            person_category="active_employee",
            filing_type="long_term",
            hospital_level="secondary",
            settlement_date="2026-12-06",
            total_cost_fen=100,
            full_self_pay_fen=0,
            partial_first_self_pay_fen=0,
            hospitalization_sequence=0,
        )


def test_policy_rule_rejects_reversed_hospitalization_sequence_bounds() -> None:
    payload = valid_rule()
    payload["hospitalization_sequence_min"] = 2
    payload["hospitalization_sequence_max"] = 1

    with pytest.raises(ValidationError, match="住院次数上限"):
        PolicyRule.model_validate(payload)


def test_policy_rule_rejects_rate_outside_zero_to_one() -> None:
    with pytest.raises(ValidationError):
        PolicyRule.model_validate(
            {
                "id": "r1",
                "source_document_id": "d1",
                "source_anchor": "a1",
                "insured_region_code": "DEMO-A",
                "treatment_region_code": "DEMO-B",
                "insurance_type": "employee",
                "person_category": "active_employee",
                "filing_type": "long_term",
                "hospital_level": "secondary",
                "deductible_fen": 50000,
                "reimbursement_rate": "1.01",
                "annual_cap_fen": None,
                "effective_from": "2026-01-01",
                "effective_to": None,
                "version": "1.0.0",
                "notes": "",
            }
        )


def valid_rule() -> dict[str, object]:
    return {
        "id": "guangzhou-cross-referral-tertiary-1",
        "version": "1.0.0",
        "effective_from": "2026-01-01",
        "effective_to": None,
        "region_code": "440100",
        "insurance_type": "employee",
        "person_category": "active_employee",
        "treatment_scope": "cross_province",
        "filing_scenario": "referral",
        "hospital_level": "tertiary",
        "deductible_fen": 100000,
        "pre_fund_self_pay_rate": None,
        "rate_adjustment_points": Decimal("-10"),
        "payment_tiers": [
            {
                "lower_fen": 0,
                "upper_fen": 300000,
                "rate": "0.80",
                "label": "起付线以上至30万元",
                "evidence_ids": ["rate-tier-1"],
            },
            {
                "lower_fen": 300000,
                "upper_fen": None,
                "rate": "0.85",
                "label": "30万元以上",
                "evidence_ids": ["rate-tier-2"],
            },
        ],
        "annual_limit_fen": None,
        "annual_limit_scope": None,
        "calculation_component": "基本医保统筹基金",
        "evidence": [
            {
                "evidence_id": "deductible",
                "document_id": "guangzhou-example",
                "anchor": "deductible",
                "supports": ["deductible_fen"],
                "quoted_text": "起付标准",
                "derivation": "原文数值直接映射",
                "checked_by": "A",
                "checked_at": "2026-12-05",
            },
            {
                "evidence_id": "rate-tier-1",
                "document_id": "guangzhou-example",
                "anchor": "rates",
                "supports": ["payment_tiers[0].rate"],
                "quoted_text": "30万元以下支付比例为80%",
                "derivation": "原文比例直接映射",
                "checked_by": "A",
                "checked_at": "2026-12-05",
            },
            {
                "evidence_id": "rate-tier-2",
                "document_id": "guangzhou-example",
                "anchor": "rates",
                "supports": ["payment_tiers[1].rate"],
                "quoted_text": "30万元以上支付比例为85%",
                "derivation": "原文比例直接映射",
                "checked_by": "A",
                "checked_at": "2026-12-05",
            },
            {
                "evidence_id": "rate-adjustment",
                "document_id": "guangzhou-example",
                "anchor": "adjustment",
                "supports": ["rate_adjustment_points"],
                "quoted_text": "支付比例降低10个百分点",
                "derivation": "原文百分点直接映射为 -10",
                "checked_by": "A",
                "checked_at": "2026-12-05",
            },
        ],
        "required_inputs": ["total_cost_fen", "full_self_pay_fen"],
        "notes": "",
    }


def test_tiers_must_be_contiguous() -> None:
    payload = valid_rule()
    payment_tiers = payload["payment_tiers"]
    assert isinstance(payment_tiers, list)
    payment_tiers[1]["lower_fen"] = 400000
    with pytest.raises(ValidationError, match="支付段必须连续"):
        PolicyRule.model_validate(payload)


def test_rule_requires_evidence_for_each_unique_id() -> None:
    payload = valid_rule()
    payload["evidence"] = []
    with pytest.raises(ValidationError, match="规则必须包含证据"):
        PolicyRule.model_validate(payload)


def test_total_cost_tier_basis_requires_supporting_evidence() -> None:
    payload = valid_rule()
    payload["tier_selection"] = "whole_bill"
    payload["tier_basis"] = "total_cost"

    with pytest.raises(ValidationError, match=r"tier_basis"):
        PolicyRule.model_validate(payload)


def valid_policy_document() -> dict[str, object]:
    return {
        "id": "shanghai-pending-date",
        "title": "上海市异地就医直接结算通知",
        "issuer": "上海市医疗保障局",
        "published_at": "2022-12-30",
        "region_code": "310000",
        "region_name": "上海市",
        "region_role": "insured",
        "policy_type": "settlement",
        "source_url": "https://ybj.sh.gov.cn/example",
        "retrieved_at": "2026-12-05",
        "version": "官方原文",
        "sections": [
            {
                "heading": "适用范围",
                "text": "异地就医直接结算执行参保地待遇政策。",
                "anchor": "scope",
            }
        ],
    }


def test_pending_policy_effective_date_is_explicit_and_not_invented() -> None:
    document = PolicyDocument.model_validate(
        {
            **valid_policy_document(),
            "effective_date_status": "pending_verification",
        }
    )

    assert document.effective_from is None
    assert document.effective_date_status == "pending_verification"


def test_pending_policy_cannot_carry_a_placeholder_effective_date() -> None:
    with pytest.raises(ValidationError, match="待核验.*不能填写生效日期"):
        PolicyDocument.model_validate(
            {
                **valid_policy_document(),
                "effective_from": "2022-12-30",
                "effective_date_status": "pending_verification",
            }
        )


def test_rough_estimate_rejects_reversed_fund_rate_range() -> None:
    with pytest.raises(ValidationError, match="基金支付比例范围上下界顺序错误"):
        RoughReimbursementEstimate(
            policy_scope_fen=100_000,
            fund_payment_min_fen=40_000,
            fund_payment_max_fen=70_000,
            personal_total_min_fen=30_000,
            personal_total_max_fen=60_000,
            fund_rate_min=Decimal("0.70"),
            fund_rate_max=Decimal("0.40"),
        )


def test_rough_estimate_rejects_fund_payment_above_policy_scope() -> None:
    with pytest.raises(ValidationError, match="基金支付上限不能超过政策范围内费用"):
        RoughReimbursementEstimate(
            policy_scope_fen=100_000,
            fund_payment_min_fen=40_000,
            fund_payment_max_fen=100_001,
            personal_total_min_fen=0,
            personal_total_max_fen=60_000,
            fund_rate_min=Decimal("0.40"),
            fund_rate_max=Decimal("0.70"),
        )
