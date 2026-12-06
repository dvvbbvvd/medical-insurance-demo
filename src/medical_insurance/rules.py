"""按参保条件、结算日期和规则版本选择可计算的演示医保规则。"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date
from enum import StrEnum

from pydantic import Field

from medical_insurance.models import (
    CalculationInput,
    DomainModel,
    FilingScenario,
    FilingType,
    HospitalLevel,
    PolicyRule,
    RuleGap,
)
from medical_insurance.regions import RegionCatalog


class RuleMatchStatus(StrEnum):
    """规则匹配结果。"""

    matched = "matched"
    range_estimated = "range_estimated"
    condition_insufficient = "condition_insufficient"
    expired_only = "expired_only"
    not_found = "not_found"


class RuleMatch(DomainModel):
    """规则匹配结果及其可追溯候选信息。"""

    status: RuleMatchStatus
    rule: PolicyRule | None = None
    rules: list[PolicyRule] = Field(default_factory=list)
    gap: RuleGap | None = None
    candidate_rule_ids: list[str] = Field(default_factory=list)
    missing_conditions: list[str] = Field(default_factory=list)
    warning: str = ""


def _same_legacy_conditions(data: CalculationInput, rule: PolicyRule) -> bool:
    return (
        data.insured_region_code == rule.insured_region_code
        and data.treatment_region_code == rule.treatment_region_code
        and data.insurance_type == rule.insurance_type
        and data.person_category == rule.person_category
        and data.filing_type == rule.filing_type
        and data.hospital_level == rule.hospital_level
    )


_FILING_SCENARIOS: dict[FilingType, FilingScenario] = {
    FilingType.long_term: FilingScenario.long_term,
    FilingType.referral: FilingScenario.referral,
    FilingType.emergency: FilingScenario.emergency,
    FilingType.none: FilingScenario.unfiled,
}


def _filing_matches(data: CalculationInput, rule: PolicyRule) -> bool:
    if rule.filing_scenario is not None:
        return rule.filing_scenario is _FILING_SCENARIOS[data.filing_type]
    return rule.filing_type is None or rule.filing_type is data.filing_type


def _hospitalization_sequence_matches(
    data: CalculationInput,
    rule: PolicyRule,
) -> bool:
    return (
        rule.hospitalization_sequence_min
        <= data.hospitalization_sequence
        <= (
            rule.hospitalization_sequence_max
            if rule.hospitalization_sequence_max is not None
            else data.hospitalization_sequence
        )
    )


def _canonical_conditions_match(
    data: CalculationInput,
    rule: PolicyRule,
    regions: RegionCatalog,
) -> bool:
    if not rule.region_code or data.insured_region_code != rule.region_code:
        return False
    try:
        scope = regions.settlement_scope(
            data.insured_region_code,
            data.treatment_region_code,
        )
    except KeyError:
        return False
    return (
        data.insurance_type == rule.insurance_type
        and data.person_category == rule.person_category
        and scope == rule.treatment_scope
        and _filing_matches(data, rule)
        and _hospitalization_sequence_matches(data, rule)
        and (
            rule.hospital_level is HospitalLevel.all
            or data.hospital_level == rule.hospital_level
        )
    )


def _version_tuple(rule: PolicyRule) -> tuple[int, ...]:
    if re.fullmatch(r"\d+(?:\.\d+)*", rule.version) is None:
        raise ValueError(
            f"规则 {rule.id} 的版本号 {rule.version!r} 不是点分数字，例如 2.0.1"
        )
    return tuple(int(part) for part in rule.version.split("."))


def _is_effective(rule: PolicyRule, settlement_date: date) -> bool:
    return rule.effective_from <= settlement_date and (
        rule.effective_to is None or settlement_date < rule.effective_to
    )


def _optional_conditions_match(
    data: CalculationInput,
    rule: PolicyRule,
) -> bool:
    if data.age is not None and (
        (rule.age_min is not None and data.age < rule.age_min)
        or (rule.age_max is not None and data.age > rule.age_max)
    ):
        return False
    for field_name in (
        "contribution_tier",
        "retirement_batch",
        "hospital_subtype",
    ):
        input_value = getattr(data, field_name)
        rule_value = getattr(rule, field_name)
        if (
            input_value is not None
            and rule_value is not None
            and input_value != rule_value
        ):
            return False
    return True


def _condition_branch(rule: PolicyRule) -> tuple[object, ...]:
    return (
        rule.age_min,
        rule.age_max,
        rule.contribution_tier,
        rule.retirement_batch,
        rule.hospital_subtype,
    )


def _rank_key(rule: PolicyRule) -> tuple[bool, tuple[int, ...], date]:
    return (
        rule.hospital_level is not HospitalLevel.all,
        _version_tuple(rule),
        rule.effective_from,
    )


def _missing_conditions(
    data: CalculationInput,
    rules: Sequence[PolicyRule],
) -> list[str]:
    labels = (
        ("age", "年龄"),
        ("contribution_tier", "缴费档次"),
        ("retirement_batch", "退休批次"),
        ("hospital_subtype", "医院子类型"),
    )
    missing: list[str] = []
    for field_name, label in labels:
        if getattr(data, field_name) is not None:
            continue
        if field_name == "age":
            values = {
                (rule.age_min, rule.age_max)
                for rule in rules
                if rule.age_min is not None or rule.age_max is not None
            }
        else:
            values = {
                getattr(rule, field_name)
                for rule in rules
                if getattr(rule, field_name) is not None
            }
        if len(values) > 1:
            missing.append(label)
    return missing


def _expired_warning(rules: Sequence[PolicyRule], settlement_date: date) -> str:
    all_not_started = all(rule.effective_from > settlement_date for rule in rules)
    all_ended = all(
        rule.effective_to is not None and settlement_date >= rule.effective_to
        for rule in rules
    )
    if all_not_started:
        return "找到相同条件的规则，但结算日期早于规则生效日期，规则尚未生效。"
    if all_ended:
        return "找到相同条件的规则，但结算日期已达到或超过失效日期。"
    return "找到相同条件的规则，但没有规则在结算日期有效，可能已失效或尚未生效。"


def _gap_matches(
    gap: RuleGap,
    data: CalculationInput,
    regions: RegionCatalog | None,
) -> bool:
    if gap.region_code != data.insured_region_code:
        return False
    if gap.insurance_type is not None and gap.insurance_type is not data.insurance_type:
        return False
    if (
        gap.person_category is not None
        and gap.person_category is not data.person_category
    ):
        return False
    if gap.hospital_level is not None and gap.hospital_level is not data.hospital_level:
        return False
    if (
        gap.filing_scenario is not None
        and gap.filing_scenario is not _FILING_SCENARIOS[data.filing_type]
    ):
        return False
    if gap.treatment_scope is not None:
        if regions is None:
            return False
        try:
            scope = regions.settlement_scope(
                data.insured_region_code,
                data.treatment_region_code,
            )
        except KeyError:
            return False
        if scope is not gap.treatment_scope:
            return False
    return True


def _gap_specificity(gap: RuleGap) -> int:
    return sum(
        value is not None
        for value in (
            gap.insurance_type,
            gap.person_category,
            gap.hospital_level,
            gap.treatment_scope,
            gap.filing_scenario,
        )
    )


def _relevant_city_gap(
    gaps: Sequence[RuleGap],
    data: CalculationInput,
    regions: RegionCatalog | None,
) -> RuleGap | None:
    matching_gaps = [
        gap for gap in gaps if _gap_matches(gap, data, regions)
    ]
    return max(
        matching_gaps,
        key=_gap_specificity,
        default=None,
    )


def match_policy_rule(
    data: CalculationInput,
    rules: Sequence[PolicyRule],
    gaps: Sequence[RuleGap] = (),
    regions: RegionCatalog | None = None,
) -> RuleMatch:
    """选择与输入条件最匹配的唯一规则。

    有效区间为 ``effective_from <= settlement_date < effective_to``。
    精确医院等级优先于 ``all``；同级规则再比较点分整数版本和生效日期。
    传入真实地区目录时按参保城市、就医城市计算出的省内或跨省范围匹配。
    """

    if regions is None:
        conditioned_rules = [
            rule
            for rule in rules
            if _same_legacy_conditions(data, rule)
            and _hospitalization_sequence_matches(data, rule)
        ]
    else:
        conditioned_rules = [
            rule
            for rule in rules
            if _canonical_conditions_match(data, rule, regions)
        ]
    if not conditioned_rules:
        gap = _relevant_city_gap(gaps, data, regions)
        if gap is not None:
            return RuleMatch(
                status=RuleMatchStatus.condition_insufficient,
                gap=gap,
                warning=gap.explanation,
            )
        return RuleMatch(
            status=RuleMatchStatus.not_found,
            warning="没有找到参保城市、险种、就医条件和结算范围匹配的规则。",
        )

    optional_rules = [
        rule
        for rule in conditioned_rules
        if _optional_conditions_match(data, rule)
    ]
    if not optional_rules:
        gap = _relevant_city_gap(gaps, data, regions)
        if gap is not None:
            return RuleMatch(
                status=RuleMatchStatus.condition_insufficient,
                gap=gap,
                warning=gap.explanation,
            )
        return RuleMatch(
            status=RuleMatchStatus.not_found,
            warning="没有找到与年龄、缴费档次、退休批次或医院子类型匹配的规则。",
        )

    ranked_rules = sorted(optional_rules, key=_rank_key, reverse=True)
    candidate_rule_ids = [rule.id for rule in ranked_rules]
    selected_by_branch: dict[tuple[object, ...], PolicyRule] = {}
    for rule in ranked_rules:
        branch = _condition_branch(rule)
        if branch not in selected_by_branch and _is_effective(
            rule,
            data.settlement_date,
        ):
            selected_by_branch[branch] = rule

    if not selected_by_branch:
        return RuleMatch(
            status=RuleMatchStatus.expired_only,
            rule=ranked_rules[0],
            candidate_rule_ids=candidate_rule_ids,
            warning=_expired_warning(ranked_rules, data.settlement_date),
        )

    selected_rules = sorted(
        selected_by_branch.values(),
        key=lambda rule: rule.id,
        reverse=False,
    )
    warnings: list[str] = []
    current_version_warnings: list[str] = []
    by_branch = {
        branch: [
            rule
            for rule in ranked_rules
            if _condition_branch(rule) == branch
            and _is_effective(rule, data.settlement_date)
        ]
        for branch in selected_by_branch
    }
    for effective_rules in by_branch.values():
        if len(effective_rules) > 1:
            selected_rule = effective_rules[0]
            current_version_warnings.append(
                f"条件分支存在 {len(effective_rules)} 个在结算日期有效的规则版本，"
                f"已采用版本 {selected_rule.version}（生效日 "
                f"{selected_rule.effective_from.isoformat()}）。"
            )
    if current_version_warnings:
        warnings.extend(dict.fromkeys(current_version_warnings))

    missing_conditions = _missing_conditions(data, selected_rules)
    if len(selected_rules) == 1:
        return RuleMatch(
            status=RuleMatchStatus.matched,
            rule=selected_rules[0],
            rules=selected_rules,
            candidate_rule_ids=candidate_rule_ids,
            warning="".join(warnings),
        )

    warnings.append(
        "缺少" + "、".join(missing_conditions) + "，当前显示合法候选规则的范围。"
    )
    return RuleMatch(
        status=RuleMatchStatus.range_estimated,
        rules=selected_rules,
        candidate_rule_ids=candidate_rule_ids,
        missing_conditions=missing_conditions,
        warning="".join(warnings),
    )
