import pytest
from pydantic import ValidationError

from medical_insurance.models import CalculationInput, PolicyRule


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
