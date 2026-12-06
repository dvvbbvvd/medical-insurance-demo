from decimal import Decimal

import pytest

import medical_insurance.calculator as calculator_module
from medical_insurance.calculator import (
    calculate_reimbursement,
    calculate_reimbursement_range,
)
from medical_insurance.models import CalculationResult


def evidence(
    evidence_id: str,
    *supported_fields: str,
) -> dict[str, object]:
    return {
        "evidence_id": evidence_id,
        "document_id": "demo-filing",
        "anchor": "filing-long-term",
        "supports": list(supported_fields),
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


def test_whole_bill_tier_selection_applies_one_rate_to_the_entire_base(
    make_input,
    make_rule,
) -> None:
    rule = make_rule(
        deductible_fen=0,
        tier_selection="whole_bill",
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
                "label": "三万元及以下",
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
            total_cost_fen=40_000,
            full_self_pay_fen=0,
            partial_first_self_pay_fen=0,
        ),
        rule,
    )

    assert result.uncapped_payment_fen == 36_000
    assert len(result.tier_breakdown) == 1
    assert result.tier_breakdown[0].label == "三万元以上"
    assert result.tier_breakdown[0].amount_fen == 40_000
    assert result.tier_breakdown[0].effective_rate == Decimal("0.90")


def test_whole_bill_tier_can_be_selected_by_total_cost(
    make_input,
    make_rule,
) -> None:
    rule = make_rule(
        deductible_fen=0,
        tier_selection="whole_bill",
        tier_basis="total_cost",
        evidence=[
            evidence("deductible", "deductible_fen"),
            evidence("rate-1", "payment_tiers[0].rate"),
            evidence("rate-2", "payment_tiers[1].rate"),
            evidence("tier-basis", "tier_basis"),
        ],
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": 3_000_000,
                "rate": "0.80",
                "label": "三万元以下",
                "evidence_ids": ["rate-1"],
            },
            {
                "lower_fen": 3_000_000,
                "upper_fen": None,
                "rate": "0.90",
                "label": "三万元以上",
                "evidence_ids": ["rate-2"],
            },
        ],
    )

    result = calculate_reimbursement(
        make_input(
            total_cost_fen=5_000_000,
            full_self_pay_fen=2_500_000,
            partial_first_self_pay_fen=0,
        ),
        rule,
    )

    assert result.payable_base_fen == 2_500_000
    assert result.tier_breakdown[0].label == "三万元以上"
    assert result.tier_breakdown[0].amount_fen == 2_500_000
    assert result.basic_payment_fen == 2_250_000


@pytest.mark.parametrize(
    ("total_cost_fen", "expected_label", "expected_rate"),
    [
        (3_000_000, "三万元及以下", Decimal("0.80")),
        (3_000_001, "三万元以上", Decimal("0.90")),
    ],
)
def test_total_cost_tier_boundary_uses_upper_band_until_exceeded(
    make_input,
    make_rule,
    total_cost_fen: int,
    expected_label: str,
    expected_rate: Decimal,
) -> None:
    rule = make_rule(
        deductible_fen=0,
        tier_selection="whole_bill",
        tier_basis="total_cost",
        evidence=[
            evidence("deductible", "deductible_fen"),
            evidence("rate-1", "payment_tiers[0].rate"),
            evidence("rate-2", "payment_tiers[1].rate"),
            evidence("tier-basis", "tier_basis"),
        ],
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": 3_000_000,
                "rate": "0.80",
                "label": "三万元及以下",
                "evidence_ids": ["rate-1"],
            },
            {
                "lower_fen": 3_000_000,
                "upper_fen": None,
                "rate": "0.90",
                "label": "三万元以上",
                "evidence_ids": ["rate-2"],
            },
        ],
    )

    result = calculate_reimbursement(
        make_input(
            total_cost_fen=total_cost_fen,
            full_self_pay_fen=0,
            partial_first_self_pay_fen=0,
        ),
        rule,
    )

    assert result.tier_breakdown[0].label == expected_label
    assert result.tier_breakdown[0].effective_rate == expected_rate


def test_whole_bill_tier_selection_does_not_pay_when_base_is_zero(
    make_input,
    make_rule,
) -> None:
    rule = make_rule(
        deductible_fen=50_000,
        tier_selection="whole_bill",
        evidence=[
            evidence("deductible", "deductible_fen"),
            evidence("rate", "payment_tiers[0].rate"),
        ],
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": None,
                "rate": "0.80",
                "label": "起付线以上",
                "evidence_ids": ["rate"],
            }
        ],
    )

    result = calculate_reimbursement(
        make_input(
            total_cost_fen=40_000,
            full_self_pay_fen=0,
            partial_first_self_pay_fen=0,
        ),
        rule,
    )

    assert result.payable_base_fen == 0
    assert result.uncapped_payment_fen == 0
    assert result.tier_breakdown == []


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


def test_remaining_cap_cannot_exceed_rule_cap(make_rule, make_input) -> None:
    result = calculate_reimbursement(
        make_input(remaining_cap_fen=20_000),
        make_rule(annual_cap_fen=1_000),
    )

    assert result.basic_payment_fen == 1_000
    assert result.cap_limited_fen == 23_500
    assert result.annual_limit_applied_fen == 1_000
    assert any("限额截断" in warning for warning in result.warnings)
    assert_personal_burden_identity(result)


def test_zero_remaining_cap_produces_zero_fund_payment(
    make_rule,
    make_input,
) -> None:
    result = calculate_reimbursement(
        make_input(remaining_cap_fen=0),
        make_rule(annual_cap_fen=20_000),
    )

    assert result.annual_limit_applied_fen == 0
    assert result.basic_payment_fen == 0
    assert result.cap_limited_fen == result.uncapped_payment_fen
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
    assert result.annual_limit_applied_fen is None
    assert any("未配置年度限额" in warning for warning in result.warnings)
    assert_personal_burden_identity(result)


def test_every_step_references_the_matched_rule(make_rule, make_input) -> None:
    rule = make_rule(id="traceable-rule")

    result = calculate_reimbursement(make_input(), rule)

    assert len(result.steps) == 6
    assert {step.rule_id for step in result.steps} == {rule.id}


def test_secondary_layer_pays_amount_above_primary_cap(
    make_input,
    make_rule,
) -> None:
    rule = make_rule(
        id="shanghai-secondary-demo",
        deductible_fen=0,
        annual_limit_fen=500_000,
        annual_limit_scope="统筹基金最高支付限额",
        evidence=[
            evidence("deductible", "deductible_fen"),
            evidence("primary-rate", "payment_tiers[0].rate"),
            evidence(
                "primary-limit",
                "annual_limit_fen",
                "annual_limit_scope",
            ),
            evidence(
                "secondary",
                "secondary_payments[0].lower_fen",
                "secondary_payments[0].rate",
            ),
        ],
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": None,
                "rate": "0.85",
                "label": "统筹基金支付",
                "evidence_ids": ["primary-rate"],
            }
        ],
        secondary_payments=[
            {
                "layer_id": "supplementary",
                "label": "统筹限额以上附加基金",
                "lower_fen": 500_000,
                "upper_fen": None,
                "rate": "0.80",
                "annual_limit_fen": None,
                "evidence_ids": ["secondary"],
            }
        ],
    )

    result = calculate_reimbursement(
        make_input(
            total_cost_fen=1_000_000,
            full_self_pay_fen=0,
            partial_first_self_pay_fen=0,
        ),
        rule,
    )

    assert result.primary_payment_fen == 500_000
    assert result.secondary_payment_fen == 280_000
    assert result.basic_payment_fen == 780_000
    assert result.personal_total_fen == 220_000
    assert_personal_burden_identity(result)


def test_range_returns_min_max_over_candidate_rules(
    make_input,
    make_rule,
    make_document,
) -> None:
    low = make_rule(
        id="low",
        deductible_fen=0,
        evidence=[
            evidence("deductible", "deductible_fen"),
            evidence("rate", "payment_tiers[0].rate"),
        ],
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": None,
                "rate": "0.60",
                "label": "低档候选",
                "evidence_ids": ["rate"],
            }
        ],
    )
    high = make_rule(
        id="high",
        deductible_fen=0,
        evidence=[
            evidence("deductible", "deductible_fen"),
            evidence("rate", "payment_tiers[0].rate"),
        ],
        payment_tiers=[
            {
                "lower_fen": 0,
                "upper_fen": None,
                "rate": "0.90",
                "label": "高档候选",
                "evidence_ids": ["rate"],
            }
        ],
    )

    result = calculate_reimbursement_range(
        make_input(),
        [high, low],
        {"demo-filing": make_document()},
        missing_conditions=["缴费档次"],
    )

    assert [candidate.rule_id for candidate in result.candidate_results] == [
        "high",
        "low",
    ]
    assert result.fund_payment_min_fen == 51_000
    assert result.fund_payment_max_fen == 76_500
    assert result.personal_total_min_fen == 23_500
    assert result.personal_total_max_fen == 49_000
    assert result.missing_conditions == ["缴费档次"]


def test_rough_range_uses_fixed_course_demo_rates(make_input) -> None:
    result = calculator_module.calculate_rough_reimbursement_range(
        make_input(
            total_cost_fen=1_200_000,
            full_self_pay_fen=120_000,
            partial_first_self_pay_fen=60_000,
        )
    )

    assert result.policy_scope_fen == 1_020_000
    assert result.fund_payment_min_fen == 408_000
    assert result.fund_payment_max_fen == 714_000
    assert result.personal_total_min_fen == 486_000
    assert result.personal_total_max_fen == 792_000
    assert result.fund_rate_min == Decimal("0.40")
    assert result.fund_rate_max == Decimal("0.70")
    assert any("课程演示粗估" in item for item in result.warnings)
