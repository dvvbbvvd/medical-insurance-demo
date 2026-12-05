from dataclasses import dataclass
from datetime import date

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
            name="广州跨省转诊三级医院",
            input_overrides={
                "total_cost_fen": 1_000_000,
                "full_self_pay_fen": 10_000,
                "partial_first_self_pay_fen": 5_000,
            },
            rule_id="guangzhou-referral-tertiary-fixture",
            basic_payment_fen=648_750,
            personal_total_fen=351_250,
            cap_limited_fen=0,
        ),
    ],
    ids=lambda scenario: scenario.name,
)
def test_fixed_demo_scenarios_have_reproducible_results(
    scenario: DemoScenario,
    runtime_services,
) -> None:
    data = runtime_services.calculation_input.model_copy(
        update=scenario.input_overrides
    )
    matched = match_policy_rule(
        data,
        runtime_services.repository.list_rules(),
        runtime_services.repository.list_rule_gaps(),
        runtime_services.regions,
    )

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
) -> None:
    data = runtime_services.calculation_input.model_copy(
        update={
            "total_cost_fen": 0,
            "full_self_pay_fen": 0,
            "partial_first_self_pay_fen": 0,
        }
    )
    matched = match_policy_rule(
        data,
        runtime_services.repository.list_rules(),
        runtime_services.repository.list_rule_gaps(),
        runtime_services.regions,
    )
    assert matched.rule is not None

    result = calculate_reimbursement(data, matched.rule)

    assert result.basic_payment_fen == 0
    assert result.personal_total_fen == 0
    assert len(result.steps) == 6


def test_self_pay_equal_to_total_cost_leaves_nothing_payable(
    runtime_services,
) -> None:
    data = runtime_services.calculation_input.model_copy(
        update={
            "total_cost_fen": 100_000,
            "full_self_pay_fen": 90_000,
            "partial_first_self_pay_fen": 10_000,
        }
    )
    matched = match_policy_rule(
        data,
        runtime_services.repository.list_rules(),
        runtime_services.repository.list_rule_gaps(),
        runtime_services.regions,
    )
    assert matched.rule is not None

    result = calculate_reimbursement(data, matched.rule)

    assert result.basic_payment_fen == 0
    assert result.personal_total_fen == data.total_cost_fen


def test_expired_rule_is_not_available_for_calculation(
    runtime_services,
) -> None:
    data: CalculationInput = runtime_services.calculation_input.model_copy(
        update={"settlement_date": date(2027, 1, 1)}
    )

    matched = match_policy_rule(
        data,
        runtime_services.repository.list_rules(),
        runtime_services.repository.list_rule_gaps(),
        runtime_services.regions,
    )

    assert matched.status is RuleMatchStatus.expired_only
    assert matched.warning
