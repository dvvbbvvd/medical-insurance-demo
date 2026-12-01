from decimal import Decimal

from medical_insurance.calculator import calculate_reimbursement
from medical_insurance.models import CalculationResult


def assert_personal_burden_identity(result: CalculationResult) -> None:
    components = (
        result.full_self_pay_fen
        + result.partial_first_self_pay_fen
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
