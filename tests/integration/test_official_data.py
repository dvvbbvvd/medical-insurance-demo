import json
from datetime import date
from itertools import product
from pathlib import Path

import pytest

from medical_insurance.calculator import (
    calculate_reimbursement,
    calculate_reimbursement_range,
    calculate_rough_reimbursement_range,
)
from medical_insurance.models import CalculationInput
from medical_insurance.policy_loader import load_policy_package
from medical_insurance.regions import RegionCatalog
from medical_insurance.rules import RuleMatchStatus, match_policy_rule

MUNICIPALITY_CODES = ("110000", "120000", "310000", "500000")
PROVINCE_CITY_CODES = (
    ("440000", "440100"),
    ("320000", "320100"),
    ("230000", "230100"),
    ("610000", "610100"),
    ("330000", "330100"),
)
REQUIRED_CITY_CODES = {
    "110000",
    "120000",
    "310000",
    "500000",
    "440100",
    "320100",
    "230100",
    "610100",
    "330100",
}
COMPUTABLE_CITY_CODES = {
    "110000",
    "120000",
    "310000",
    "440100",
    "330100",
}
GAPPED_CITY_CODES = {
    "500000",
    "320100",
    "230100",
    "610100",
}


def test_every_required_city_has_payment_rule_or_official_gap() -> None:
    package = load_policy_package("data/policies", "data/rules")
    covered = {
        rule.region_code
        for rule in package.rules
        if rule.payment_tiers
    }
    gapped = {gap.region_code for gap in package.rule_gaps}

    assert REQUIRED_CITY_CODES <= covered | gapped


def test_every_required_insured_treatment_city_pair_has_a_reimbursement_amount() -> None:
    package = load_policy_package("data/policies", "data/rules")
    catalog = RegionCatalog(package.regions)
    city_codes = sorted(REQUIRED_CITY_CODES)
    basic_conditions = {
        "110000": ("resident", "resident_adult"),
        "120000": ("resident", "resident_adult"),
        "310000": ("resident", "resident_adult"),
        "500000": ("resident", "resident_adult"),
        "440100": ("employee", "active_employee"),
        "320100": ("employee", "active_employee"),
        "230100": ("employee", "active_employee"),
        "610100": ("employee", "active_employee"),
        "330100": ("employee", "active_employee"),
    }

    for insured_region_code in city_codes:
        insurance_type, person_category = basic_conditions[insured_region_code]
        for treatment_region_code in city_codes:
            data = CalculationInput.model_validate(
                {
                    "insured_region_code": insured_region_code,
                    "treatment_region_code": treatment_region_code,
                    "insurance_type": insurance_type,
                    "person_category": person_category,
                    "filing_type": "long_term",
                    "hospital_level": "tertiary",
                    "hospitalization_sequence": 1,
                    "settlement_date": "2026-12-06",
                    "total_cost_fen": 1_200_000,
                    "full_self_pay_fen": 120_000,
                    "partial_first_self_pay_fen": 60_000,
                }
            )

            matched = match_policy_rule(
                data,
                package.rules,
                package.rule_gaps,
                catalog,
            )

            if matched.status is RuleMatchStatus.matched:
                assert matched.rule is not None
                result = calculate_reimbursement(data, matched.rule)
                assert result.basic_payment_fen >= 0
                continue
            if matched.status is RuleMatchStatus.range_estimated:
                assert matched.rules
                result_range = calculate_reimbursement_range(
                    data,
                    matched.rules,
                    {document.id: document for document in package.documents},
                    matched.missing_conditions,
                )
                fund_min = result_range.fund_payment_min_fen
                fund_max = result_range.fund_payment_max_fen
                personal_min = result_range.personal_total_min_fen
                personal_max = result_range.personal_total_max_fen
            else:
                rough = calculate_rough_reimbursement_range(data)
                fund_min = rough.fund_payment_min_fen
                fund_max = rough.fund_payment_max_fen
                personal_min = rough.personal_total_min_fen
                personal_max = rough.personal_total_max_fen
                assert any("课程演示粗估" in item for item in rough.warnings)

            assert fund_min <= fund_max
            assert personal_min <= personal_max
            assert fund_min >= 0
            assert personal_max <= data.total_cost_fen


def test_computable_cities_have_payment_rules() -> None:
    package = load_policy_package("data/policies", "data/rules")
    covered = {
        rule.region_code
        for rule in package.rules
        if rule.payment_tiers
    }

    assert COMPUTABLE_CITY_CODES <= covered


def test_gapped_cities_have_official_documents_and_no_payment_rules() -> None:
    package = load_policy_package("data/policies", "data/rules")
    documents = {document.id: document for document in package.documents}

    for region_code in GAPPED_CITY_CODES:
        city_rules = [
            rule for rule in package.rules if rule.region_code == region_code
        ]
        city_gaps = [
            gap for gap in package.rule_gaps if gap.region_code == region_code
        ]

        assert city_rules == []
        assert city_gaps
        for gap in city_gaps:
            assert gap.policy_document_ids
            assert gap.missing_fields
            assert gap.explanation
            for document_id in gap.policy_document_ids:
                document = documents[document_id]
                assert document.source_status == "official_gov"
                assert document.source_checked_at is not None


def test_coverage_status_matches_rules_and_gaps_for_required_cities() -> None:
    package = load_policy_package("data/policies", "data/rules")
    coverage = {
        item["region_code"]: item
        for item in json.loads(
            Path("data/catalog/coverage.json").read_text(encoding="utf-8")
        )["regions"]
    }

    for region_code in REQUIRED_CITY_CODES:
        item = coverage[region_code]
        rules = [
            rule for rule in package.rules if rule.region_code == region_code
        ]
        gaps = [
            gap for gap in package.rule_gaps if gap.region_code == region_code
        ]

        if region_code in COMPUTABLE_CITY_CODES:
            assert item["status"] == "computable"
            assert item["rule_status"] == "computable"
            assert rules
        else:
            assert item["status"] == "gap"
            assert item["rule_status"] == "gap"
            assert rules == []
            assert gaps


def test_each_rule_evidence_quote_exists_in_anchor() -> None:
    package = load_policy_package("data/policies", "data/rules")
    documents = {
        document.id: document
        for document in package.documents
    }

    for rule in package.rules:
        for evidence in rule.evidence:
            document = documents[evidence.document_id]
            sections = {
                section.anchor: section
                for section in document.sections
            }
            assert evidence.quoted_text in sections[evidence.anchor].text


@pytest.mark.parametrize("region_code", MUNICIPALITY_CODES)
def test_municipality_has_searchable_official_policy(region_code: str) -> None:
    package = load_policy_package("data/policies", "data/rules")
    documents = [
        document
        for document in package.documents
        if region_code in document.region_codes
    ]

    assert documents
    assert all(
        document.source_url.startswith(("https://", "http://"))
        for document in documents
    )
    assert all(document.source_status == "official_gov" for document in documents)
    assert all(document.source_checked_at is not None for document in documents)


def test_coverage_marks_every_municipality_as_computable_or_gapped() -> None:
    package = load_policy_package("data/policies", "data/rules")
    coverage = {
        item["region_code"]: item
        for item in json.loads(
            Path("data/catalog/coverage.json").read_text(encoding="utf-8")
        )["regions"]
    }

    for region_code in MUNICIPALITY_CODES:
        item = coverage[region_code]
        rules = [
            rule
            for rule in package.rules
            if rule.region_code == region_code
        ]
        gaps = [
            gap
            for gap in package.rule_gaps
            if gap.region_code == region_code
        ]

        assert item["status"] in {"computable", "gap"}
        if item["status"] == "computable":
            assert rules
            for rule in rules:
                supported = {
                    field
                    for evidence in rule.evidence
                    for field in evidence.supports
                }
                assert "deductible_fen" in supported
                assert any(
                    field.startswith("payment_tiers[")
                    for field in supported
                )
        else:
            assert gaps
            assert not rules
            assert item["rule_status"] == "gap"
            for gap in gaps:
                assert gap.policy_document_ids
                assert {
                    "insurance_type",
                    "person_category",
                    "hospital_level",
                    "deductible_fen",
                    "payment_tiers",
                    "annual_limit_fen",
                } <= set(gap.missing_fields)


def test_municipality_effective_dates_only_use_explicit_official_dates() -> None:
    package = load_policy_package("data/policies", "data/rules")
    documents = {
        document.id: document for document in package.documents
    }

    assert documents["tianjin-ybj-2022-5"].effective_date_status == "verified"
    assert documents["tianjin-ybj-2022-5"].effective_from == date(2023, 1, 1)
    assert documents["tianjin-ybj-2022-5"].effective_to is None
    assert documents["shanghai-ybj-2022-cross-province"].effective_date_status == (
        "pending_verification"
    )
    assert documents["shanghai-ybj-2022-cross-province"].effective_from is None
    assert documents["shanghai-ybj-2022-cross-province"].effective_to is None
    assert documents["chongqing-ybj-2022-26"].effective_date_status == (
        "pending_verification"
    )
    assert documents["chongqing-ybj-2022-26"].effective_from is None
    assert documents["chongqing-ybj-2022-26"].effective_to is None


def test_new_city_benefit_documents_have_explicit_dates() -> None:
    package = load_policy_package("data/policies", "data/rules")
    documents = {
        document.id: document for document in package.documents
    }

    expected = {
        "beijing-resident-benefits-2017": (
            date(2018, 1, 1),
            None,
        ),
        "tianjin-ybj-2022-5": (
            date(2023, 1, 1),
            None,
        ),
        "tianjin-resident-benefits-2025": (
            date(2026, 1, 1),
            date(2027, 1, 1),
        ),
        "shanghai-ybj-2022-cross-province": (
            None,
            None,
        ),
        "shanghai-resident-benefits-2025": (
            date(2026, 1, 1),
            date(2031, 1, 1),
        ),
        "chongqing-ybj-2022-26": (
            None,
            None,
        ),
        "hangzhou-benefits-2025": (
            date(2026, 1, 1),
            None,
        ),
    }

    for document_id, (effective_from, effective_to) in expected.items():
        assert document_id in documents
        document = documents[document_id]
        assert document.effective_from == effective_from
        assert document.effective_to == effective_to

    for document_id in (
        "tianjin-ybj-2022-5",
        "shanghai-ybj-2022-cross-province",
        "chongqing-ybj-2022-26",
    ):
        assert documents[document_id].effective_date_status == (
            "pending_verification"
            if document_id != "tianjin-ybj-2022-5"
            else "verified"
        )


@pytest.mark.parametrize(
    ("province_code", "city_code"),
    PROVINCE_CITY_CODES,
)
def test_city_inherits_searchable_province_policy(
    province_code: str, city_code: str
) -> None:
    package = load_policy_package("data/policies", "data/rules")

    assert any(
        province_code in document.region_codes
        for document in package.documents
    )
    assert any(
        rule.region_code == city_code for rule in package.rules
    ) or any(gap.region_code == city_code for gap in package.rule_gaps)


def test_guangzhou_official_benefit_document_has_verified_dates() -> None:
    package = load_policy_package("data/policies", "data/rules")
    document = next(
        item
        for item in package.documents
        if item.id == "guangzhou-employee-benefits-2022"
    )

    assert document.document_number == "穗医保规字〔2022〕2号"
    assert document.source_url == (
        "https://www.gz.gov.cn/gfxwj/sbmgfxwj/gzsylbzj/"
        "content/post_8689748.html"
    )
    assert document.source_status == "official_gov"
    assert document.source_checked_at == date(2026, 12, 6)
    assert document.effective_date_status == "verified"
    assert document.effective_from == date(2022, 12, 1)
    assert document.effective_to == date(2027, 1, 1)
    assert document.region_codes == ["440100"]


def test_guangzhou_employee_rules_cover_every_supported_combination() -> None:
    package = load_policy_package("data/policies", "data/rules")
    rules = [rule for rule in package.rules if rule.region_code == "440100"]

    expected_combinations = set(
        product(
            ("active_employee", "retired_employee"),
            ("primary", "secondary", "tertiary"),
            ("long_term", "referral", "emergency", "unfiled"),
            ("within_province", "cross_province"),
        )
    )
    actual_combinations = {
        (
            rule.person_category.value,
            rule.hospital_level.value,
            rule.filing_scenario.value,
            rule.treatment_scope.value,
        )
        for rule in rules
    }

    assert len(rules) == 48
    assert actual_combinations == expected_combinations
    assert all(rule.annual_limit_fen is None for rule in rules)
    assert all(rule.calculation_component == "基本医保统筹基金" for rule in rules)
    assert all(rule.effective_from == date(2022, 12, 1) for rule in rules)
    assert all(rule.effective_to == date(2027, 1, 1) for rule in rules)


@pytest.mark.parametrize(
    (
        "person_category",
        "hospital_level",
        "filing_type",
        "treatment_region_code",
        "total_cost_fen",
        "deductible_fen",
        "expected_payment_fen",
    ),
    [
        (
            "active_employee",
            "tertiary",
            "long_term",
            "320100",
            10_000_000,
            100_000,
            7_920_000,
        ),
        (
            "retired_employee",
            "secondary",
            "referral",
            "440000",
            2_000_000,
            50_000,
            1_745_250,
        ),
        (
            "active_employee",
            "tertiary",
            "none",
            "320100",
            10_000_000,
            100_000,
            6_930_000,
        ),
    ],
)
def test_guangzhou_employee_reimbursement_examples(
    person_category: str,
    hospital_level: str,
    filing_type: str,
    treatment_region_code: str,
    total_cost_fen: int,
    deductible_fen: int,
    expected_payment_fen: int,
) -> None:
    package = load_policy_package("data/policies", "data/rules")
    data = CalculationInput.model_validate(
        {
            "insured_region_code": "440100",
            "treatment_region_code": treatment_region_code,
            "insurance_type": "employee",
            "person_category": person_category,
            "filing_type": filing_type,
            "hospital_level": hospital_level,
            "settlement_date": "2026-12-06",
            "total_cost_fen": total_cost_fen,
            "full_self_pay_fen": 0,
            "partial_first_self_pay_fen": 0,
        }
    )

    matched = match_policy_rule(
        data,
        package.rules,
        package.rule_gaps,
        RegionCatalog(package.regions),
    )

    assert matched.status is RuleMatchStatus.matched
    assert matched.rule is not None
    result = calculate_reimbursement(data, matched.rule)
    assert result.deductible_applied_fen == deductible_fen
    assert result.basic_payment_fen == expected_payment_fen
    assert "未配置年度限额，本次未执行限额截断。" in result.warnings


def test_guangzhou_employee_rules_expire_at_declared_right_open_boundary() -> None:
    package = load_policy_package("data/policies", "data/rules")
    data = CalculationInput.model_validate(
        {
            "insured_region_code": "440100",
            "treatment_region_code": "320100",
            "insurance_type": "employee",
            "person_category": "active_employee",
            "filing_type": "long_term",
            "hospital_level": "tertiary",
            "settlement_date": "2027-01-01",
            "total_cost_fen": 10_000_000,
            "full_self_pay_fen": 0,
            "partial_first_self_pay_fen": 0,
        }
    )

    matched = match_policy_rule(
        data,
        package.rules,
        package.rule_gaps,
        RegionCatalog(package.regions),
    )

    assert matched.status is RuleMatchStatus.expired_only
    assert "失效日期" in matched.warning


def test_guangzhou_keeps_resident_rule_gap_while_employee_is_computable() -> None:
    package = load_policy_package("data/policies", "data/rules")
    coverage = {
        item["region_code"]: item
        for item in json.loads(
            Path("data/catalog/coverage.json").read_text(encoding="utf-8")
        )["regions"]
    }
    resident_gaps = [
        gap
        for gap in package.rule_gaps
        if gap.region_code == "440100"
        and gap.insurance_type is not None
        and gap.insurance_type.value == "resident"
    ]

    assert coverage["440100"]["status"] == "computable"
    assert coverage["440100"]["rule_status"] == "computable"
    assert len(resident_gaps) == 1
    assert "居民医保" in resident_gaps[0].explanation


def test_beijing_official_resident_benefit_document_has_verified_metadata() -> None:
    package = load_policy_package("data/policies", "data/rules")
    document = next(
        item
        for item in package.documents
        if item.id == "beijing-resident-benefits-2017"
    )

    assert document.title == "北京市城乡居民基本医疗保险办法实施细则"
    assert document.document_number == "京人社农合发〔2017〕250号"
    assert document.source_url == (
        "https://ybj.beijing.gov.cn/zwgk/2024zcwj/"
        "202406/t20240612_3710806.html"
    )
    assert document.source_status == "official_gov"
    assert document.source_checked_at == date(2026, 12, 6)
    assert document.effective_date_status == "verified"
    assert document.effective_from == date(2018, 1, 1)
    assert document.effective_to is None
    assert document.region_codes == ["110000"]


def test_beijing_resident_rules_cover_verified_person_and_sequence_groups() -> None:
    package = load_policy_package("data/policies", "data/rules")
    rules = [
        rule for rule in package.rules if rule.region_code == "110000"
    ]

    expected_groups = {
        *product(
            ("resident_adult",),
            ("primary", "secondary", "tertiary"),
            ("within_province", "cross_province"),
            ("initial", "subsequent"),
        ),
        *product(
            ("resident_student", "resident_child"),
            ("primary", "secondary", "tertiary"),
            ("within_province", "cross_province"),
            ("initial",),
        ),
    }
    actual_groups = {
        (
            rule.person_category.value,
            rule.hospital_level.value,
            rule.treatment_scope.value,
            (
                "initial"
                if rule.hospitalization_sequence_max == 1
                else "subsequent"
            ),
        )
        for rule in rules
    }

    assert len(rules) == 24
    assert actual_groups == expected_groups
    assert all(rule.insurance_type.value == "resident" for rule in rules)
    assert all(rule.annual_limit_fen == 20_000_000 for rule in rules)
    assert all(
        rule.annual_limit_scope == "城乡居民医保基金累计最高支付数额"
        for rule in rules
    )
    assert all(rule.rate_adjustment_points == 0 for rule in rules)
    assert all(rule.pre_fund_self_pay_rate is None for rule in rules)

    for rule in rules:
        supported = {
            field
            for evidence in rule.evidence
            for field in evidence.supports
        }
        assert "deductible_fen" in supported
        assert "payment_tiers[0].rate" in supported
        assert "annual_limit_fen" in supported
        assert "annual_limit_scope" in supported


def test_beijing_is_computable_for_residents_and_keeps_employee_gap() -> None:
    package = load_policy_package("data/policies", "data/rules")
    coverage = {
        item["region_code"]: item
        for item in json.loads(
            Path("data/catalog/coverage.json").read_text(encoding="utf-8")
        )["regions"]
    }
    gaps = [
        gap for gap in package.rule_gaps if gap.region_code == "110000"
    ]

    assert coverage["110000"] == {
        "region_code": "110000",
        "status": "computable",
        "policy_searchable": True,
        "rule_status": "computable",
        "hospital_status": "recommendable",
    }
    assert len(gaps) == 1
    assert gaps[0].insurance_type is not None
    assert gaps[0].insurance_type.value == "employee"
    assert "居民医保住院规则" in gaps[0].explanation
    assert "职工医保" in gaps[0].explanation


@pytest.mark.parametrize(
    (
        "person_category",
        "hospital_level",
        "hospitalization_sequence",
        "expected_deductible_fen",
        "expected_payment_fen",
    ),
    [
        (
            "resident_adult",
            "tertiary",
            1,
            130_000,
            652_500,
        ),
        (
            "resident_adult",
            "tertiary",
            2,
            65_000,
            701_250,
        ),
        (
            "resident_student",
            "secondary",
            1,
            40_000,
            748_800,
        ),
        (
            "resident_child",
            "primary",
            1,
            15_000,
            788_000,
        ),
    ],
)
def test_beijing_resident_reimbursement_examples(
    person_category: str,
    hospital_level: str,
    hospitalization_sequence: int,
    expected_deductible_fen: int,
    expected_payment_fen: int,
) -> None:
    package = load_policy_package("data/policies", "data/rules")
    data = CalculationInput.model_validate(
        {
            "insured_region_code": "110000",
            "treatment_region_code": "310000",
            "insurance_type": "resident",
            "person_category": person_category,
            "filing_type": "long_term",
            "hospital_level": hospital_level,
            "hospitalization_sequence": hospitalization_sequence,
            "settlement_date": "2026-12-06",
            "total_cost_fen": 1_000_000,
            "full_self_pay_fen": 0,
            "partial_first_self_pay_fen": 0,
        }
    )

    matched = match_policy_rule(
        data,
        package.rules,
        package.rule_gaps,
        RegionCatalog(package.regions),
    )

    assert matched.status is RuleMatchStatus.matched
    assert matched.rule is not None
    result = calculate_reimbursement(data, matched.rule)
    assert result.deductible_applied_fen == expected_deductible_fen
    assert result.basic_payment_fen == expected_payment_fen
    assert result.annual_limit_applied_fen == 20_000_000


@pytest.mark.parametrize(
    ("contribution_tier", "expected_payment_fen"),
    [
        ("high", 712_500),
        ("low", 617_500),
    ],
)
def test_tianjin_resident_reimbursement_examples(
    contribution_tier: str,
    expected_payment_fen: int,
) -> None:
    package = load_policy_package("data/policies", "data/rules")
    data = CalculationInput.model_validate(
        {
            "insured_region_code": "120000",
            "treatment_region_code": "110000",
            "insurance_type": "resident",
            "person_category": "resident_adult",
            "filing_type": "long_term",
            "hospital_level": "tertiary",
            "hospitalization_sequence": 1,
            "settlement_date": "2026-12-06",
            "total_cost_fen": 1_000_000,
            "full_self_pay_fen": 0,
            "partial_first_self_pay_fen": 0,
            "contribution_tier": contribution_tier,
        }
    )

    matched = match_policy_rule(
        data,
        package.rules,
        package.rule_gaps,
        RegionCatalog(package.regions),
    )

    assert matched.status is RuleMatchStatus.matched
    assert matched.rule is not None
    result = calculate_reimbursement(data, matched.rule)
    assert result.deductible_applied_fen == 50_000
    assert result.basic_payment_fen == expected_payment_fen


def test_tianjin_omitting_contribution_tier_returns_range() -> None:
    package = load_policy_package("data/policies", "data/rules")
    data = CalculationInput.model_validate(
        {
            "insured_region_code": "120000",
            "treatment_region_code": "110000",
            "insurance_type": "resident",
            "person_category": "resident_adult",
            "filing_type": "long_term",
            "hospital_level": "tertiary",
            "settlement_date": "2026-12-06",
            "total_cost_fen": 1_000_000,
            "full_self_pay_fen": 0,
            "partial_first_self_pay_fen": 0,
        }
    )

    matched = match_policy_rule(
        data,
        package.rules,
        package.rule_gaps,
        RegionCatalog(package.regions),
    )

    assert matched.status is RuleMatchStatus.range_estimated
    assert len(matched.rules) == 2
    assert "缴费档次" in matched.missing_conditions


@pytest.mark.parametrize(
    ("age", "expected_payment_fen"),
    [
        (60, 679_000),
        (59, 582_000),
    ],
)
def test_shanghai_resident_reimbursement_examples(
    age: int,
    expected_payment_fen: int,
) -> None:
    package = load_policy_package("data/policies", "data/rules")
    data = CalculationInput.model_validate(
        {
            "insured_region_code": "310000",
            "treatment_region_code": "110000",
            "insurance_type": "resident",
            "person_category": "resident_adult",
            "filing_type": "long_term",
            "hospital_level": "tertiary",
            "settlement_date": "2026-12-06",
            "total_cost_fen": 1_000_000,
            "full_self_pay_fen": 0,
            "partial_first_self_pay_fen": 0,
            "age": age,
        }
    )

    matched = match_policy_rule(
        data,
        package.rules,
        package.rule_gaps,
        RegionCatalog(package.regions),
    )

    assert matched.status is RuleMatchStatus.matched
    assert matched.rule is not None
    result = calculate_reimbursement(data, matched.rule)
    assert result.deductible_applied_fen == 30_000
    assert result.basic_payment_fen == expected_payment_fen


def test_shanghai_omitting_age_returns_range() -> None:
    package = load_policy_package("data/policies", "data/rules")
    data = CalculationInput.model_validate(
        {
            "insured_region_code": "310000",
            "treatment_region_code": "110000",
            "insurance_type": "resident",
            "person_category": "resident_adult",
            "filing_type": "long_term",
            "hospital_level": "tertiary",
            "settlement_date": "2026-12-06",
            "total_cost_fen": 1_000_000,
            "full_self_pay_fen": 0,
            "partial_first_self_pay_fen": 0,
        }
    )

    matched = match_policy_rule(
        data,
        package.rules,
        package.rule_gaps,
        RegionCatalog(package.regions),
    )

    assert matched.status is RuleMatchStatus.range_estimated
    assert len(matched.rules) == 2
    assert "年龄" in matched.missing_conditions


@pytest.mark.parametrize(
    (
        "insurance_type",
        "person_category",
        "expected_payment_fen",
    ),
    [
        ("employee", "active_employee", 754_400),
        ("employee", "retired_employee", 791_200),
        ("resident", "resident_adult", 644_000),
    ],
)
def test_hangzhou_reimbursement_examples(
    insurance_type: str,
    person_category: str,
    expected_payment_fen: int,
) -> None:
    package = load_policy_package("data/policies", "data/rules")
    data = CalculationInput.model_validate(
        {
            "insured_region_code": "330100",
            "treatment_region_code": "320100",
            "insurance_type": insurance_type,
            "person_category": person_category,
            "filing_type": "long_term",
            "hospital_level": "tertiary",
            "hospital_subtype": "tertiary",
            "settlement_date": "2026-12-06",
            "total_cost_fen": 1_000_000,
            "full_self_pay_fen": 0,
            "partial_first_self_pay_fen": 0,
        }
    )

    matched = match_policy_rule(
        data,
        package.rules,
        package.rule_gaps,
        RegionCatalog(package.regions),
    )

    assert matched.status is RuleMatchStatus.matched
    assert matched.rule is not None
    result = calculate_reimbursement(data, matched.rule)
    assert result.deductible_applied_fen == 80_000
    assert result.basic_payment_fen == expected_payment_fen
