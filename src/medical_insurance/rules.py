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
    condition_insufficient = "condition_insufficient"
    expired_only = "expired_only"
    not_found = "not_found"


class RuleMatch(DomainModel):
    """规则匹配结果及其可追溯候选信息。"""

    status: RuleMatchStatus
    rule: PolicyRule | None = None
    gap: RuleGap | None = None
    candidate_rule_ids: list[str] = Field(default_factory=list)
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


def _relevant_city_gap(
    gaps: Sequence[RuleGap],
    insured_region_code: str,
) -> RuleGap | None:
    return next(
        (gap for gap in gaps if gap.region_code == insured_region_code),
        None,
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
            rule for rule in rules if _same_legacy_conditions(data, rule)
        ]
    else:
        conditioned_rules = [
            rule
            for rule in rules
            if _canonical_conditions_match(data, rule, regions)
        ]
    if not conditioned_rules:
        gap = _relevant_city_gap(gaps, data.insured_region_code)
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

    ranked_rules = sorted(
        conditioned_rules,
        key=lambda rule: (
            rule.hospital_level is not HospitalLevel.all,
            _version_tuple(rule),
            rule.effective_from,
        ),
        reverse=True,
    )
    candidate_rule_ids = [rule.id for rule in ranked_rules]
    effective_rules = [
        rule for rule in ranked_rules if _is_effective(rule, data.settlement_date)
    ]

    if not effective_rules:
        return RuleMatch(
            status=RuleMatchStatus.expired_only,
            rule=ranked_rules[0],
            candidate_rule_ids=candidate_rule_ids,
            warning=_expired_warning(ranked_rules, data.settlement_date),
        )

    selected_rule = effective_rules[0]
    warning = ""
    if len(effective_rules) > 1:
        warning = (
            f"存在 {len(effective_rules)} 个在结算日期有效的规则版本，"
            f"已采用版本 {selected_rule.version}（生效日 "
            f"{selected_rule.effective_from.isoformat()}）。"
        )

    return RuleMatch(
        status=RuleMatchStatus.matched,
        rule=selected_rule,
        candidate_rule_ids=candidate_rule_ids,
        warning=warning,
    )
