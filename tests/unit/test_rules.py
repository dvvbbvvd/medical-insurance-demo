import pytest

from medical_insurance.rules import match_policy_rule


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
