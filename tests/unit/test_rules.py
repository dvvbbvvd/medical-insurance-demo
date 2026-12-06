import pytest

from medical_insurance.regions import RegionCatalog
from medical_insurance.rules import RuleMatchStatus, match_policy_rule


def test_cross_province_rule_does_not_match_within_province(
    make_input, make_rule, region_catalog: RegionCatalog
) -> None:
    rule = make_rule(treatment_scope="cross_province")
    data = make_input(insured_region_code="440100", treatment_region_code="440100")

    result = match_policy_rule(data, [rule], [], region_catalog)

    assert result.status is RuleMatchStatus.not_found


def test_hospital_level_all_matches_tertiary(
    make_input, make_rule, region_catalog: RegionCatalog
) -> None:
    rule = make_rule(hospital_level="all")
    data = make_input(
        insured_region_code="440100",
        treatment_region_code="320100",
    )

    assert match_policy_rule(data, [rule], [], region_catalog).rule is rule


def test_exact_hospital_level_wins_before_version(
    make_input, make_rule, region_catalog: RegionCatalog
) -> None:
    exact_rule = make_rule(
        id="exact-tertiary",
        hospital_level="tertiary",
        version="1.0.0",
    )
    all_rule = make_rule(
        id="all-hospitals-newer-version",
        hospital_level="all",
        version="9.0.0",
    )
    data = make_input(
        insured_region_code="440100",
        treatment_region_code="320100",
        hospital_level="tertiary",
    )

    result = match_policy_rule(data, [all_rule, exact_rule], [], region_catalog)

    assert result.rule is exact_rule


def test_rule_gap_returns_condition_insufficient(
    make_input, make_gap, region_catalog: RegionCatalog
) -> None:
    result = match_policy_rule(
        make_input(insured_region_code="320100"),
        [],
        [
            make_gap(
                region_code="320100",
                missing_fields=["payment_tiers[0].rate"],
            )
        ],
        region_catalog,
    )

    assert result.status is RuleMatchStatus.condition_insufficient
    assert result.gap is not None
    assert result.gap.missing_fields == ["payment_tiers[0].rate"]


def test_hospitalization_sequence_selects_matching_rule(
    make_input,
    make_rule,
) -> None:
    first_rule = make_rule(
        id="first-hospitalization",
        hospitalization_sequence_min=1,
        hospitalization_sequence_max=1,
    )
    later_rule = make_rule(
        id="second-and-later-hospitalization",
        hospitalization_sequence_min=2,
    )

    first = match_policy_rule(
        make_input(hospitalization_sequence=1),
        [later_rule, first_rule],
    )
    later = match_policy_rule(
        make_input(hospitalization_sequence=3),
        [later_rule, first_rule],
    )

    assert first.rule is first_rule
    assert later.rule is later_rule


def test_rule_gap_is_filtered_by_current_conditions(
    make_input,
    make_gap,
    region_catalog: RegionCatalog,
) -> None:
    employee_gap = make_gap(
        region_code="110000",
        insurance_type="employee",
        missing_fields=["payment_tiers[0].rate"],
        explanation="北京职工医保测试缺口。",
    )
    resident_gap = make_gap(
        region_code="110000",
        insurance_type="resident",
        missing_fields=["deductible_fen"],
        explanation="北京居民医保测试缺口。",
    )

    result = match_policy_rule(
        make_input(
            insured_region_code="110000",
            treatment_region_code="440100",
            insurance_type="employee",
        ),
        [],
        [resident_gap, employee_gap],
        region_catalog,
    )

    assert result.status is RuleMatchStatus.condition_insufficient
    assert result.gap is employee_gap


def test_effective_from_is_inclusive_and_effective_to_is_exclusive(
    make_rule, make_input
) -> None:
    rule = make_rule(
        effective_from="2026-01-01",
        effective_to="2026-12-31",
        version="1.0.0",
    )

    result = match_policy_rule(
        make_input(settlement_date="2026-01-01"),
        [rule],
    )

    assert result.status.value == "matched"
    assert result.rule == rule

    result = match_policy_rule(
        make_input(settlement_date="2026-12-31"),
        [rule],
    )

    assert result.status.value == "expired_only"
    assert result.rule == rule


def test_highest_version_wins_and_is_reported(make_rule, make_input) -> None:
    rules = [
        make_rule(id="old-rule", version="1.9.0"),
        make_rule(id="new-rule", version="2.0.0"),
    ]

    result = match_policy_rule(make_input(), rules)

    assert result.status.value == "matched"
    assert result.rule is not None
    assert result.rule.id == "new-rule"
    assert result.candidate_rule_ids == ["new-rule", "old-rule"]
    assert result.warning


def test_versions_are_compared_as_dot_separated_numbers(make_rule, make_input) -> None:
    rules = [
        make_rule(id="version-1-9", version="1.9.0"),
        make_rule(id="version-1-10", version="1.10.0"),
    ]

    result = match_policy_rule(make_input(), rules)

    assert result.rule is not None
    assert result.rule.version == "1.10.0"


def test_newer_effective_date_breaks_a_version_tie(make_rule, make_input) -> None:
    rules = [
        make_rule(id="older-effective-date", effective_from="2026-01-01"),
        make_rule(id="newer-effective-date", effective_from="2026-06-01"),
    ]

    result = match_policy_rule(make_input(), rules)

    assert result.rule is not None
    assert result.rule.id == "newer-effective-date"


def test_expired_rules_are_returned_for_explanation(make_rule, make_input) -> None:
    rules = [
        make_rule(
            id="expired-v1",
            version="1.0.0",
            effective_to="2026-06-30",
        ),
        make_rule(
            id="expired-v2",
            version="2.0.0",
            effective_to="2026-07-31",
        ),
    ]

    result = match_policy_rule(
        make_input(settlement_date="2026-11-29"),
        rules,
    )

    assert result.status.value == "expired_only"
    assert result.rule is not None
    assert result.rule.id == "expired-v2"
    assert result.warning


def test_no_rule_with_same_conditions_returns_not_found(make_rule, make_input) -> None:
    different_rule = make_rule(hospital_level="tertiary")

    result = match_policy_rule(
        make_input(hospital_level="secondary"),
        [different_rule],
    )

    assert result.status.value == "not_found"
    assert result.rule is None
    assert result.candidate_rule_ids == []
    assert result.warning


def test_invalid_version_is_rejected_for_a_matching_rule(make_rule, make_input) -> None:
    rule = make_rule(id="invalid-version-rule", version="2.0.beta")

    with pytest.raises(ValueError, match="invalid-version-rule"):
        match_policy_rule(make_input(), [rule])


def test_unset_age_keeps_age_specific_rules_as_range(
    make_input,
    make_rule,
    region_catalog: RegionCatalog,
) -> None:
    under_60 = make_rule(id="under-60", age_min=0, age_max=59)
    over_60 = make_rule(id="over-60", age_min=60, age_max=None)

    result = match_policy_rule(
        make_input(
            insured_region_code="440100",
            treatment_region_code="320100",
            age=None,
        ),
        [under_60, over_60],
        [],
        region_catalog,
    )

    assert result.status is RuleMatchStatus.range_estimated
    assert [rule.id for rule in result.rules] == ["over-60", "under-60"]
    assert result.missing_conditions == ["年龄"]


def test_selected_age_keeps_only_matching_rule(
    make_input,
    make_rule,
    region_catalog: RegionCatalog,
) -> None:
    under_60 = make_rule(id="under-60", age_min=0, age_max=59)
    over_60 = make_rule(id="over-60", age_min=60, age_max=None)

    result = match_policy_rule(
        make_input(
            insured_region_code="440100",
            treatment_region_code="320100",
            age=65,
        ),
        [under_60, over_60],
        [],
        region_catalog,
    )

    assert result.status is RuleMatchStatus.matched
    assert result.rule is over_60


def test_range_deduplicates_older_versions_per_condition_branch(
    make_input,
    make_rule,
    region_catalog: RegionCatalog,
) -> None:
    rules = [
        make_rule(id="low-v1", contribution_tier="low", version="1.0.0"),
        make_rule(id="low-v2", contribution_tier="low", version="2.0.0"),
        make_rule(id="high-v1", contribution_tier="high", version="1.0.0"),
    ]

    result = match_policy_rule(
        make_input(
            insured_region_code="440100",
            treatment_region_code="320100",
            contribution_tier=None,
        ),
        rules,
        [],
        region_catalog,
    )

    assert [rule.id for rule in result.rules] == ["high-v1", "low-v2"]
