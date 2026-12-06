"""使用整数“分”和 Decimal 比例完成可解释的报销测算。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal

from medical_insurance.models import (
    CalculationInput,
    CalculationResult,
    CalculationStep,
    CandidateCalculation,
    PolicyDocument,
    PolicyRule,
    ReimbursementRange,
    RoughReimbursementEstimate,
    TierBasis,
    TierCalculation,
    TierSelection,
)


def _round_rate_to_fen(amount_fen: int, rate: Decimal) -> int:
    rounded = (Decimal(amount_fen) * rate).quantize(
        Decimal("1"),
        rounding=ROUND_HALF_UP,
    )
    return int(rounded)


def _evidence_ids_for(rule: PolicyRule, *supported_fields: str) -> list[str]:
    """按证据支持的政策字段筛选 ID，同时保持规则文件中的原始顺序。"""

    requested = set(supported_fields)
    return [
        item.evidence_id
        for item in rule.evidence
        if requested.intersection(item.supports)
    ]


def _format_rate(rate: Decimal) -> str:
    percentage = (rate * Decimal("100")).quantize(Decimal("0.01"))
    return f"{percentage}%"


def calculate_reimbursement(
    data: CalculationInput,
    rule: PolicyRule,
) -> CalculationResult:
    """根据一条已匹配且有效的规则计算医保支付和个人负担。"""

    policy_scope_fen = max(
        data.total_cost_fen
        - data.full_self_pay_fen
        - data.partial_first_self_pay_fen,
        0,
    )
    pre_fund_self_pay_fen = _round_rate_to_fen(
        policy_scope_fen,
        rule.pre_fund_self_pay_rate or Decimal("0"),
    )
    policy_scope_after_pre_fund_fen = max(
        policy_scope_fen - pre_fund_self_pay_fen,
        0,
    )
    deductible_applied_fen = min(
        policy_scope_after_pre_fund_fen,
        rule.deductible_fen,
    )
    payable_base_fen = max(
        policy_scope_fen
        - pre_fund_self_pay_fen
        - deductible_applied_fen,
        0,
    )

    tier_breakdown: list[TierCalculation] = []
    effective_rate_notes: list[str] = []
    tier_evidence_ids: list[str] = []
    adjustment_evidence_ids = _evidence_ids_for(rule, "rate_adjustment_points")
    if rule.payment_tiers:
        uncapped_payment_fen = 0
        if rule.tier_selection is TierSelection.whole_bill:
            selected_tiers = []
            if payable_base_fen > 0:
                tier_basis_fen = (
                    data.total_cost_fen
                    if rule.tier_basis is TierBasis.total_cost
                    else payable_base_fen
                )
                selected_tier = next(
                    (
                        tier
                        for tier in rule.payment_tiers
                        if tier.lower_fen <= tier_basis_fen
                        and (
                            tier.upper_fen is None
                            or tier_basis_fen <= tier.upper_fen
                        )
                    ),
                    None,
                )
                if selected_tier is None:
                    raise ValueError("档位选择金额未命中任何支付段")
                selected_tiers = [(selected_tier, payable_base_fen)]
        else:
            selected_tiers = []
            for tier in rule.payment_tiers:
                if tier.upper_fen is None:
                    tier_amount_fen = max(
                        payable_base_fen - tier.lower_fen,
                        0,
                    )
                else:
                    tier_ceiling_fen = min(
                        payable_base_fen,
                        tier.upper_fen,
                    )
                    tier_amount_fen = max(
                        tier_ceiling_fen - tier.lower_fen,
                        0,
                    )
                selected_tiers.append((tier, tier_amount_fen))

        for tier, tier_amount_fen in selected_tiers:
            adjusted_rate = (
                tier.rate + rule.rate_adjustment_points / Decimal("100")
            )
            effective_rate = min(Decimal("1"), max(Decimal("0"), adjusted_rate))
            payment_fen = _round_rate_to_fen(tier_amount_fen, effective_rate)
            evidence_ids = list(tier.evidence_ids)
            if rule.rate_adjustment_points != 0:
                evidence_ids.extend(
                    evidence_id
                    for evidence_id in adjustment_evidence_ids
                    if evidence_id not in evidence_ids
                )
            tier_breakdown.append(
                TierCalculation(
                    label=tier.label,
                    lower_fen=tier.lower_fen,
                    upper_fen=tier.upper_fen,
                    amount_fen=tier_amount_fen,
                    original_rate=tier.rate,
                    rate_adjustment_points=rule.rate_adjustment_points,
                    effective_rate=effective_rate,
                    payment_fen=payment_fen,
                    evidence_ids=evidence_ids,
                )
            )
            tier_evidence_ids.extend(
                evidence_id
                for evidence_id in tier.evidence_ids
                if evidence_id not in tier_evidence_ids
            )
            effective_rate_notes.append(
                f"{tier.label}：原始比例 {_format_rate(tier.rate)}，"
                f"调整 {rule.rate_adjustment_points:+.2f} 个百分点，"
                f"有效比例 {_format_rate(effective_rate)}。"
            )
            uncapped_payment_fen += payment_fen
    else:
        if rule.reimbursement_rate is None:
            raise ValueError("规则未提供可计算的支付比例")
        uncapped_payment_fen = _round_rate_to_fen(
            payable_base_fen,
            rule.reimbursement_rate,
        )

    rate_evidence_ids = list(tier_evidence_ids)
    if rule.rate_adjustment_points != 0:
        rate_evidence_ids.extend(
            evidence_id
            for evidence_id in adjustment_evidence_ids
            if evidence_id not in rate_evidence_ids
        )
    if rule.tier_basis is TierBasis.total_cost:
        rate_evidence_ids.extend(
            evidence_id
            for evidence_id in _evidence_ids_for(rule, "tier_basis")
            if evidence_id not in rate_evidence_ids
        )
    pre_fund_evidence_ids = _evidence_ids_for(rule, "pre_fund_self_pay_rate")
    deductible_evidence_ids = _evidence_ids_for(rule, "deductible_fen")
    annual_limit_evidence_ids = _evidence_ids_for(
        rule,
        "annual_limit_fen",
        "annual_limit_scope",
    )

    warnings: list[str] = []
    rule_cap_fen = rule.annual_limit_fen
    if rule_cap_fen is None:
        rule_cap_fen = rule.annual_cap_fen
    if data.remaining_cap_fen is None:
        cap_fen = rule_cap_fen
        if cap_fen is not None:
            warnings.append(
                "本年度尚未使用基本医保额度；已按规则年度限额进行演示计算。"
            )
    elif rule_cap_fen is None:
        cap_fen = data.remaining_cap_fen
    else:
        cap_fen = min(rule_cap_fen, data.remaining_cap_fen)

    if cap_fen is None:
        primary_payment_fen = uncapped_payment_fen
        warnings.append("未配置年度限额，本次未执行限额截断。")
    else:
        primary_payment_fen = min(uncapped_payment_fen, cap_fen)

    amount_above_primary_fen = uncapped_payment_fen - primary_payment_fen
    secondary_payment_fen = 0
    secondary_evidence_ids: list[str] = []
    secondary_steps: list[CalculationStep] = []
    for layer in rule.secondary_payments:
        if layer.upper_fen is None:
            layer_amount_fen = max(
                uncapped_payment_fen - layer.lower_fen,
                0,
            )
        else:
            layer_amount_fen = max(
                min(uncapped_payment_fen, layer.upper_fen) - layer.lower_fen,
                0,
            )
        layer_payment_fen = _round_rate_to_fen(layer_amount_fen, layer.rate)
        if layer.annual_limit_fen is not None:
            layer_payment_fen = min(
                layer_payment_fen,
                layer.annual_limit_fen,
            )
        secondary_payment_fen += layer_payment_fen
        secondary_evidence_ids.extend(
            evidence_id
            for evidence_id in layer.evidence_ids
            if evidence_id not in secondary_evidence_ids
        )
        secondary_steps.append(
            CalculationStep(
                name=f"第二支付层：{layer.label}",
                input_values={
                    "第一层理论支付额": uncapped_payment_fen,
                    "本层下限": layer.lower_fen,
                    "本层上限": (
                        layer.upper_fen
                        if layer.upper_fen is not None
                        else "不设上限"
                    ),
                    "本层比例": format(layer.rate, "f"),
                    "本层年度限额": (
                        layer.annual_limit_fen
                        if layer.annual_limit_fen is not None
                        else "未配置"
                    ),
                },
                formula=(
                    "min(ROUND_HALF_UP(本层金额 × 本层比例), 本层年度限额)"
                    if layer.annual_limit_fen is not None
                    else "ROUND_HALF_UP(本层金额 × 本层比例)"
                ),
                output_fen=layer_payment_fen,
                rule_id=rule.id,
                evidence_ids=layer.evidence_ids,
            )
        )

    basic_payment_fen = primary_payment_fen + secondary_payment_fen
    cap_limited_fen = (
        amount_above_primary_fen - secondary_payment_fen
        if rule.secondary_payments
        else amount_above_primary_fen
    )
    if data.remaining_cap_fen is not None and cap_limited_fen > 0:
        warnings.append("已按本年度剩余限额截断。")

    coinsurance_fen = max(payable_base_fen - uncapped_payment_fen, 0)
    personal_total_fen = (
        data.full_self_pay_fen
        + data.partial_first_self_pay_fen
        + pre_fund_self_pay_fen
        + deductible_applied_fen
        + coinsurance_fen
        + cap_limited_fen
    )
    cap_input: int | str = cap_fen if cap_fen is not None else "未配置"
    annual_limit_applied_fen = cap_fen

    steps: list[CalculationStep] = [
        CalculationStep(
            name="政策范围内费用",
            input_values={
                "医疗总费用": data.total_cost_fen,
                "目录外全自费": data.full_self_pay_fen,
                "乙类先自付": data.partial_first_self_pay_fen,
            },
            formula="max(总费用 - 目录外全自费 - 乙类先自付, 0)",
            output_fen=policy_scope_fen,
            rule_id=rule.id,
            evidence_ids=_evidence_ids_for(
                rule,
                "total_cost_fen",
                "full_self_pay_fen",
                "partial_first_self_pay_fen",
            ),
        )
    ]
    if rule.pre_fund_self_pay_rate is not None:
        steps.append(
            CalculationStep(
                name="政策先行自付",
                input_values={
                    "政策范围内费用": policy_scope_fen,
                    "先行自付比例": format(rule.pre_fund_self_pay_rate, "f"),
                },
                formula="ROUND_HALF_UP(政策范围内费用 × 先行自付比例)",
                output_fen=pre_fund_self_pay_fen,
                rule_id=rule.id,
                evidence_ids=pre_fund_evidence_ids,
            )
        )
    steps.extend(
        [
        CalculationStep(
            name="起付线",
            input_values={
                "政策范围内费用": policy_scope_fen,
                "规则起付线": rule.deductible_fen,
            },
            formula=(
                "min(max(政策范围内费用 - 政策先行自付, 0), 规则起付线)"
            ),
            output_fen=deductible_applied_fen,
            rule_id=rule.id,
            evidence_ids=deductible_evidence_ids,
        ),
        CalculationStep(
            name="可支付基数",
            input_values={
                "政策范围内费用": policy_scope_fen,
                "政策先行自付": pre_fund_self_pay_fen,
                "实际起付线": deductible_applied_fen,
            },
            formula="max(政策范围内费用 - 政策先行自付 - 实际起付线, 0)",
            output_fen=payable_base_fen,
            rule_id=rule.id,
            evidence_ids=list(
                dict.fromkeys(
                    pre_fund_evidence_ids + deductible_evidence_ids
                )
            ),
        ),
        CalculationStep(
            name="比例计算",
            input_values={
                "可支付基数": payable_base_fen,
                "医疗总费用": data.total_cost_fen,
                "档位选择依据": (
                    "医疗总费用"
                    if rule.tier_basis is TierBasis.total_cost
                    else "可支付基数"
                ),
                "支付段数": (
                    len(rule.payment_tiers)
                    if rule.tier_selection is TierSelection.progressive
                    else len(tier_breakdown)
                ),
                "百分点调整": format(rule.rate_adjustment_points, "f"),
            },
            formula=(
                "Σ ROUND_HALF_UP(各支付段金额 × "
                "clamp(原始比例 + 百分点调整 / 100, 0, 1))"
                if rule.tier_selection is TierSelection.progressive
                else (
                    "ROUND_HALF_UP(可支付基数 × "
                    "clamp(命中档位比例 + 百分点调整 / 100, 0, 1))"
                )
            ),
            output_fen=uncapped_payment_fen,
            rule_id=rule.id,
            evidence_ids=rate_evidence_ids,
        ),
        *secondary_steps,
        CalculationStep(
            name="限额修正",
            input_values={
                "未封顶支付额": uncapped_payment_fen,
                "第一层基金支付": primary_payment_fen,
                "第二层基金支付": secondary_payment_fen,
                "年度限额": cap_input,
            },
            formula=(
                "第一层理论支付额 - 第一层基金支付 - 第二层基金支付"
                if rule.secondary_payments
                else "未封顶支付额 - 基本医保支付"
            ),
            output_fen=cap_limited_fen,
            rule_id=rule.id,
            evidence_ids=list(
                dict.fromkeys(
                    annual_limit_evidence_ids + secondary_evidence_ids
                )
            ),
        ),
        CalculationStep(
            name="基本医保支付",
            input_values={
                "第一层基金支付": primary_payment_fen,
                "第二层基金支付": secondary_payment_fen,
            },
            formula="第一层基金支付 + 第二层基金支付",
            output_fen=basic_payment_fen,
            rule_id=rule.id,
            evidence_ids=list(
                dict.fromkeys(
                    annual_limit_evidence_ids + secondary_evidence_ids
                )
            ),
        ),
        ]
    )

    return CalculationResult(
        policy_scope_fen=policy_scope_fen,
        pre_fund_self_pay_fen=pre_fund_self_pay_fen,
        deductible_applied_fen=deductible_applied_fen,
        payable_base_fen=payable_base_fen,
        uncapped_payment_fen=uncapped_payment_fen,
        primary_payment_fen=primary_payment_fen,
        secondary_payment_fen=secondary_payment_fen,
        basic_payment_fen=basic_payment_fen,
        cap_limited_fen=cap_limited_fen,
        annual_limit_applied_fen=annual_limit_applied_fen,
        full_self_pay_fen=data.full_self_pay_fen,
        partial_first_self_pay_fen=data.partial_first_self_pay_fen,
        coinsurance_fen=coinsurance_fen,
        personal_total_fen=personal_total_fen,
        steps=steps,
        tier_breakdown=tier_breakdown,
        effective_rate_notes=effective_rate_notes,
        warnings=warnings,
    )


def calculate_reimbursement_range(
    data: CalculationInput,
    rules: Sequence[PolicyRule],
    documents: Mapping[str, PolicyDocument],
    missing_conditions: Sequence[str] = (),
) -> ReimbursementRange:
    """对缺失细分条件下的全部合法候选规则计算支付范围。"""

    if not rules:
        raise ValueError("范围测算至少需要一条候选规则")

    for rule in rules:
        missing_documents = {
            item.document_id
            for item in rule.evidence
            if item.document_id not in documents
        }
        if missing_documents:
            raise ValueError(
                f"规则 {rule.id} 引用的政策文档未提供："
                + "、".join(sorted(missing_documents))
            )

    candidates = [
        CandidateCalculation(
            rule_id=rule.id,
            rule=rule,
            result=calculate_reimbursement(data, rule),
            conditions={
                "age_min": rule.age_min,
                "age_max": rule.age_max,
                "contribution_tier": rule.contribution_tier,
                "retirement_batch": rule.retirement_batch,
                "hospital_subtype": rule.hospital_subtype,
            },
        )
        for rule in sorted(rules, key=lambda item: item.id)
    ]
    fund_payments = [
        candidate.result.basic_payment_fen for candidate in candidates
    ]
    personal_totals = [
        candidate.result.personal_total_fen for candidate in candidates
    ]
    return ReimbursementRange(
        candidate_results=candidates,
        fund_payment_min_fen=min(fund_payments),
        fund_payment_max_fen=max(fund_payments),
        personal_total_min_fen=min(personal_totals),
        personal_total_max_fen=max(personal_totals),
        missing_conditions=list(dict.fromkeys(missing_conditions)),
        warnings=[
            "范围仅覆盖所选规则下的合法细分条件；大病保险、医疗救助、"
            "目录差异和特殊人群待遇未纳入。"
        ],
    )


def calculate_rough_reimbursement_range(
    data: CalculationInput,
) -> RoughReimbursementEstimate:
    """政策参数不足时，使用清晰标注的课程演示比例估算金额范围。"""

    fund_rate_min = Decimal("0.40")
    fund_rate_max = Decimal("0.70")
    policy_scope_fen = max(
        data.total_cost_fen
        - data.full_self_pay_fen
        - data.partial_first_self_pay_fen,
        0,
    )
    fund_payment_min_fen = _round_rate_to_fen(
        policy_scope_fen,
        fund_rate_min,
    )
    fund_payment_max_fen = _round_rate_to_fen(
        policy_scope_fen,
        fund_rate_max,
    )
    return RoughReimbursementEstimate(
        policy_scope_fen=policy_scope_fen,
        fund_payment_min_fen=fund_payment_min_fen,
        fund_payment_max_fen=fund_payment_max_fen,
        personal_total_min_fen=(
            data.total_cost_fen - fund_payment_max_fen
        ),
        personal_total_max_fen=(
            data.total_cost_fen - fund_payment_min_fen
        ),
        fund_rate_min=fund_rate_min,
        fund_rate_max=fund_rate_max,
        assumptions=[
            "政策范围内费用 = 医疗总费用 - 目录外全自费 - 乙类先自付。",
            "基金支付下限和上限分别按政策范围内费用的 40% 和 70% 估算。",
        ],
        warnings=[
            "课程演示粗估：比例不是官方政策参数，仅用于展示报销范围。",
            (
                "未考虑起付线、人员类别、险种、备案折扣、医院等级、"
                "年度限额、目录差异、大病保险和医疗救助等因素。"
            ),
        ],
    )
