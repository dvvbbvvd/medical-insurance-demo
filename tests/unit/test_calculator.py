from decimal import Decimal

import pytest

from medical_insurance.calculator import calculate_reimbursement
from medical_insurance.models import CalculationResult


def evidence(evidence_id: str, supported_field: str) -> dict[str, object]:
    return {
        "evidence_id": evidence_id,
        "document_id": "demo-filing",
        "anchor": "filing-long-term",
        "supports": [supported_field],
        "quoted_text": "测试用医保政策原文。",
        "derivation": "测试直接引用该字段。",
        "checked_by": "A",
        "checked_at": "2026-11-29",
    }


def test_two_tiers_and_rate_adjustment(make_input, make_rule) -> None:
    rule = make_rule(
        deductible_fen=100_000,
        rate_adjustment_points=Decimal("-10"),
        evidence=[
            evidence("deductible", "deductible_fen"),
            evidence("rate-1", "payment_tiers[0].rate"),
            evidence("rate-2", "payment_tiers[1].rate"),
            evidence("adjustment", "rate_adjustment_points"),
        ],
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": 300_000,
                "rate": "0.80",
                "label": "30万元以下",
                "evidence_ids": ["rate-1"],
            },
            {
                "lower_fen": 300_000,
                "upper_fen": None,
                "rate": "0.85",
                "label": "30万元以上",
                "evidence_ids": ["rate-2"],
            },
        ],
    )

    result = calculate_reimbursement(
        make_input(total_cost_fen=500_000),
        rule,
    )

    assert result.basic_payment_fen == 273_750
    assert result.personal_total_fen == 226_250
    assert [tier.amount_fen for tier in result.tier_breakdown] == [300_000, 85_000]
    assert [tier.effective_rate for tier in result.tier_breakdown] == [
        Decimal("0.70"),
        Decimal("0.75"),
    ]


def test_pre_fund_self_pay_precedes_deductible(make_input, make_rule) -> None:
    rule = make_rule(
        deductible_fen=10_000,
        pre_fund_self_pay_rate="0.10",
        evidence=[
            evidence("deductible", "deductible_fen"),
            evidence("pre-fund", "pre_fund_self_pay_rate"),
            evidence("rate", "payment_tiers[0].rate"),
        ],
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": None,
                "rate": "0.70",
                "label": "全部",
                "evidence_ids": ["rate"],
            }
        ],
    )

    result = calculate_reimbursement(
        make_input(
            total_cost_fen=100_000,
            full_self_pay_fen=0,
            partial_first_self_pay_fen=0,
        ),
        rule,
    )

    assert result.pre_fund_self_pay_fen == 10_000
    assert result.basic_payment_fen == 56_000
    assert result.personal_total_fen == 44_000
    assert_personal_burden_identity(result)


def test_amount_exactly_at_tier_boundary_does_not_use_the_next_rate(
    make_input,
    make_rule,
) -> None:
    rule = make_rule(
        deductible_fen=0,
        evidence=[
            evidence("deductible", "deductible_fen"),
            evidence("rate-1", "payment_tiers[0].rate"),
            evidence("rate-2", "payment_tiers[1].rate"),
        ],
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": 30_000,
                "rate": "0.80",
                "label": "三万元以下",
                "evidence_ids": ["rate-1"],
            },
            {
                "lower_fen": 30_000,
                "upper_fen": None,
                "rate": "0.90",
                "label": "三万元以上",
                "evidence_ids": ["rate-2"],
            },
        ],
    )

    result = calculate_reimbursement(
        make_input(
            total_cost_fen=30_000,
            full_self_pay_fen=0,
            partial_first_self_pay_fen=0,
        ),
        rule,
    )

    assert [tier.amount_fen for tier in result.tier_breakdown] == [30_000, 0]
    assert result.basic_payment_fen == 24_000


@pytest.mark.parametrize(
    ("original_rate", "adjustment", "expected_rate", "expected_payment"),
    [
        ("0.05", "-10", Decimal("0"), 0),
        ("0.95", "10", Decimal("1"), 10_000),
    ],
)
def test_adjusted_rate_is_clamped_between_zero_and_one(
    make_input,
    make_rule,
    original_rate: str,
    adjustment: str,
    expected_rate: Decimal,
    expected_payment: int,
) -> None:
    rule = make_rule(
        deductible_fen=0,
        rate_adjustment_points=Decimal(adjustment),
        evidence=[
            evidence("deductible", "deductible_fen"),
            evidence("rate", "payment_tiers[0].rate"),
            evidence("adjustment", "rate_adjustment_points"),
        ],
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": None,
                "rate": original_rate,
                "label": "全部",
                "evidence_ids": ["rate"],
            }
        ],
    )

    result = calculate_reimbursement(
        make_input(
            total_cost_fen=10_000,
            full_self_pay_fen=0,
            partial_first_self_pay_fen=0,
        ),
        rule,
    )

    assert result.tier_breakdown[0].effective_rate == expected_rate
    assert result.basic_payment_fen == expected_payment


def test_pre_fund_and_deductible_together_do_not_exceed_policy_scope(
    make_input,
    make_rule,
) -> None:
    rule = make_rule(
        deductible_fen=60_000,
        pre_fund_self_pay_rate="0.50",
        evidence=[
            evidence("deductible", "deductible_fen"),
            evidence("pre-fund", "pre_fund_self_pay_rate"),
            evidence("rate", "payment_tiers[0].rate"),
        ],
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": None,
                "rate": "0.70",
                "label": "全部",
                "evidence_ids": ["rate"],
            }
        ],
    )

    result = calculate_reimbursement(
        make_input(
            total_cost_fen=100_000,
            full_self_pay_fen=0,
            partial_first_self_pay_fen=0,
        ),
        rule,
    )

    assert result.pre_fund_self_pay_fen == 50_000
    assert result.deductible_applied_fen == 50_000
    assert result.payable_base_fen == 0
    assert result.personal_total_fen == 100_000
    assert_personal_burden_identity(result)


def test_each_calculation_step_references_its_policy_evidence(
    make_input,
    make_rule,
) -> None:
    rule = make_rule(
        deductible_fen=10_000,
        pre_fund_self_pay_rate="0.10",
        rate_adjustment_points=Decimal("-5"),
        annual_limit_fen=50_000,
        annual_limit_scope="basic_fund_annual",
        evidence=[
            evidence("deductible", "deductible_fen"),
            evidence("pre-fund", "pre_fund_self_pay_rate"),
            evidence("rate", "payment_tiers[0].rate"),
            evidence("adjustment", "rate_adjustment_points"),
            evidence("limit", "annual_limit_fen"),
            evidence("limit-scope", "annual_limit_scope"),
        ],
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": None,
                "rate": "0.70",
                "label": "全部",
                "evidence_ids": ["rate"],
            }
        ],
    )

    result = calculate_reimbursement(make_input(), rule)
    evidence_by_step = {
        step.name: step.evidence_ids for step in result.steps
    }

    assert evidence_by_step["政策先行自付"] == ["pre-fund"]
    assert evidence_by_step["起付线"] == ["deductible"]
    assert evidence_by_step["比例计算"] == ["rate", "adjustment"]
    assert evidence_by_step["限额修正"] == ["limit", "limit-scope"]
    assert result.annual_limit_applied_fen == 50_000


def assert_personal_burden_identity(result: CalculationResult) -> None:
    components = (
        result.full_self_pay_fen
        + result.partial_first_self_pay_fen
        + result.pre_fund_self_pay_fen
        + result.deductible_applied_fen
        + result.coinsurance_fen
        + result.cap_limited_fen
    )
    assert components == result.personal_total_fen
    assert result.personal_total_fen + result.basic_payment_fen == (
        result.policy_scope_fen
        + result.full_self_pay_fen
        + result.partial_first_self_pay_fen
    )


def test_zero_cost_produces_zero_values_and_six_steps(make_rule, make_input) -> None:
    result = calculate_reimbursement(
        make_input(
            total_cost_fen=0,
            full_self_pay_fen=0,
            partial_first_self_pay_fen=0,
        ),
        make_rule(),
    )

    assert result.policy_scope_fen == 0
    assert result.payable_base_fen == 0
    assert result.basic_payment_fen == 0
    assert result.personal_total_fen == 0
    assert [step.name for step in result.steps] == [
        "政策范围内费用",
        "起付线",
        "可支付基数",
        "比例计算",
        "限额修正",
        "基本医保支付",
    ]


def test_deductible_is_capped_by_policy_scope(make_rule, make_input) -> None:
    result = calculate_reimbursement(
        make_input(
            total_cost_fen=40_000,
            full_self_pay_fen=10_000,
            partial_first_self_pay_fen=5_000,
        ),
        make_rule(deductible_fen=50_000, reimbursement_rate="0.7"),
    )

    assert result.policy_scope_fen == 25_000
    assert result.deductible_applied_fen == 25_000
    assert result.payable_base_fen == 0
    assert result.basic_payment_fen == 0
    assert result.personal_total_fen == 40_000
    assert_personal_burden_identity(result)


def test_half_fen_rounds_up(make_rule, make_input) -> None:
    rule = make_rule(
        deductible_fen=0,
        reimbursement_rate=Decimal("0.5"),
        annual_cap_fen=None,
    )

    result = calculate_reimbursement(
        make_input(
            total_cost_fen=1,
            full_self_pay_fen=0,
            partial_first_self_pay_fen=0,
        ),
        rule,
    )

    assert result.uncapped_payment_fen == 1
    assert result.basic_payment_fen == 1


def test_cap_not_reached_does_not_cut_payment(make_rule, make_input) -> None:
    result = calculate_reimbursement(
        make_input(),
        make_rule(annual_cap_fen=30_000),
    )

    assert result.uncapped_payment_fen == 24_500
    assert result.basic_payment_fen == 24_500
    assert result.cap_limited_fen == 0
    assert_personal_burden_identity(result)


def test_payment_exactly_at_cap_is_not_cut(make_rule, make_input) -> None:
    result = calculate_reimbursement(
        make_input(),
        make_rule(annual_cap_fen=24_500),
    )

    assert result.basic_payment_fen == 24_500
    assert result.cap_limited_fen == 0
    assert_personal_burden_identity(result)


def test_cap_and_personal_burden_identity(make_rule, make_input) -> None:
    rule = make_rule(
        deductible_fen=50_000,
        reimbursement_rate="0.7",
        annual_cap_fen=100_000,
    )
    result = calculate_reimbursement(make_input(total_cost_fen=500_000), rule)

    assert result.basic_payment_fen == 100_000
    components = (
        result.full_self_pay_fen
        + result.partial_first_self_pay_fen
        + result.deductible_applied_fen
        + result.coinsurance_fen
        + result.cap_limited_fen
    )
    assert components == result.personal_total_fen
    assert result.personal_total_fen == 400_000
    assert_personal_burden_identity(result)


def test_remaining_cap_takes_priority_over_rule_cap(make_rule, make_input) -> None:
    result = calculate_reimbursement(
        make_input(remaining_cap_fen=20_000),
        make_rule(annual_cap_fen=1_000),
    )

    assert result.basic_payment_fen == 20_000
    assert result.cap_limited_fen == 4_500
    assert any("限额截断" in warning for warning in result.warnings)
    assert_personal_burden_identity(result)


def test_rule_cap_is_used_with_an_explicit_assumption_when_remaining_is_absent(
    make_rule, make_input
) -> None:
    result = calculate_reimbursement(
        make_input(remaining_cap_fen=None),
        make_rule(annual_cap_fen=20_000),
    )

    assert result.basic_payment_fen == 20_000
    assert result.cap_limited_fen == 4_500
    assert any("本年度尚未使用" in warning for warning in result.warnings)
    assert_personal_burden_identity(result)


def test_no_configured_cap_does_not_cut_payment_and_warns(
    make_rule, make_input
) -> None:
    result = calculate_reimbursement(
        make_input(remaining_cap_fen=None),
        make_rule(annual_cap_fen=None),
    )

    assert result.basic_payment_fen == 24_500
    assert result.cap_limited_fen == 0
    assert any("未配置年度限额" in warning for warning in result.warnings)
    assert_personal_burden_identity(result)


def test_every_step_references_the_matched_rule(make_rule, make_input) -> None:
    rule = make_rule(id="traceable-rule")

    result = calculate_reimbursement(make_input(), rule)

    assert len(result.steps) == 6
    assert {step.rule_id for step in result.steps} == {rule.id}
