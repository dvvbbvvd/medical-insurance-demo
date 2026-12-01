from dataclasses import dataclass

import pytest

from medical_insurance.calculator import calculate_reimbursement
from medical_insurance.models import CalculationInput
from medical_insurance.rules import RuleMatchStatus, match_policy_rule


@dataclass(frozen=True, slots=True)
class DemoScenario:
    name: str
    input_overrides: dict[str, object]
    rule_id: str
    basic_payment_fen: int
    personal_total_fen: int
    cap_limited_fen: int


@pytest.mark.parametrize(
    "scenario",
    [
        DemoScenario(
            name="普通备案",
            input_overrides={},
            rule_id="demo-long-term-employee-secondary",
            basic_payment_fen=26_250,
            personal_total_fen=73_750,
            cap_limited_fen=0,
        ),
        DemoScenario(
            name="未备案",
            input_overrides={"filing_type": "none"},
            rule_id="demo-no-filing-employee-secondary",
            basic_payment_fen=0,
            personal_total_fen=100_000,
            cap_limited_fen=0,
        ),
        DemoScenario(
            name="达到支付限额",
            input_overrides={
                "insurance_type": "resident",
                "person_category": "resident_adult",
                "filing_type": "referral",
                "total_cost_fen": 1_000_000,
                "full_self_pay_fen": 50_000,
                "partial_first_self_pay_fen": 10_000,
            },
            rule_id="demo-cap-resident-secondary",
            basic_payment_fen=300_000,
            personal_total_fen=700_000,
            cap_limited_fen=291_500,
        ),
    ],
    ids=lambda scenario: scenario.name,
)
def test_fixed_demo_scenarios_have_reproducible_results(
    scenario: DemoScenario,
    make_input,
    runtime_services,
) -> None:
    data = make_input(**scenario.input_overrides)
    matched = match_policy_rule(data, runtime_services.repository.list_rules())

    assert matched.status is RuleMatchStatus.matched
    assert matched.rule is not None
    assert matched.rule.id == scenario.rule_id

    result = calculate_reimbursement(data, matched.rule)
    assert result.basic_payment_fen == scenario.basic_payment_fen
    assert result.personal_total_fen == scenario.personal_total_fen
    assert result.cap_limited_fen == scenario.cap_limited_fen
    assert result.basic_payment_fen + result.personal_total_fen == data.total_cost_fen


def test_zero_cost_keeps_all_serialized_steps(
    runtime_services,
    make_input,
) -> None:
    data = make_input(
        total_cost_fen=0,
        full_self_pay_fen=0,
        partial_first_self_pay_fen=0,
    )
    matched = match_policy_rule(data, runtime_services.repository.list_rules())
    assert matched.rule is not None

    result = calculate_reimbursement(data, matched.rule)

    assert result.basic_payment_fen == 0
    assert result.personal_total_fen == 0
    assert len(result.steps) == 6


def test_self_pay_equal_to_total_cost_leaves_nothing_payable(
    runtime_services,
    make_input,
) -> None:
    data = make_input(
        total_cost_fen=100_000,
        full_self_pay_fen=90_000,
        partial_first_self_pay_fen=10_000,
    )
    matched = match_policy_rule(data, runtime_services.repository.list_rules())
    assert matched.rule is not None

    result = calculate_reimbursement(data, matched.rule)

    assert result.basic_payment_fen == 0
    assert result.personal_total_fen == data.total_cost_fen


def test_expired_rule_is_not_available_for_calculation(
    runtime_services,
    make_input,
) -> None:
    data: CalculationInput = make_input(settlement_date="2027-01-01")

    matched = match_policy_rule(data, runtime_services.repository.list_rules())

    assert matched.status is RuleMatchStatus.expired_only
    assert matched.warning
