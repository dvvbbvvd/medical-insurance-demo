"""使用整数“分”和 Decimal 比例完成可解释的报销测算。"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from medical_insurance.models import (
    CalculationInput,
    CalculationResult,
    CalculationStep,
    PolicyRule,
)


def _round_rate_to_fen(amount_fen: int, rate: Decimal) -> int:
    rounded = (Decimal(amount_fen) * rate).quantize(
        Decimal("1"),
        rounding=ROUND_HALF_UP,
    )
    return int(rounded)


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
    deductible_applied_fen = min(policy_scope_fen, rule.deductible_fen)
    payable_base_fen = max(policy_scope_fen - deductible_applied_fen, 0)
    uncapped_payment_fen = _round_rate_to_fen(
        payable_base_fen,
        rule.reimbursement_rate,
    )

    warnings: list[str] = []
    cap_fen = data.remaining_cap_fen
    if cap_fen is None:
        cap_fen = rule.annual_cap_fen
        if cap_fen is not None:
            warnings.append(
                "本年度尚未使用基本医保额度；已按规则年度限额进行演示计算。"
            )

    if cap_fen is None:
        basic_payment_fen = uncapped_payment_fen
        warnings.append("未配置年度限额，本次未执行限额截断。")
    else:
        basic_payment_fen = min(uncapped_payment_fen, cap_fen)

    cap_limited_fen = uncapped_payment_fen - basic_payment_fen
    if data.remaining_cap_fen is not None and cap_limited_fen > 0:
        warnings.append("已按本年度剩余限额截断。")

    coinsurance_fen = max(payable_base_fen - uncapped_payment_fen, 0)
    personal_total_fen = (
        data.full_self_pay_fen
        + data.partial_first_self_pay_fen
        + deductible_applied_fen
        + coinsurance_fen
        + cap_limited_fen
    )
    cap_input: int | str = cap_fen if cap_fen is not None else "未配置"

    steps = [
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
        ),
        CalculationStep(
            name="起付线",
            input_values={
                "政策范围内费用": policy_scope_fen,
                "规则起付线": rule.deductible_fen,
            },
            formula="min(政策范围内费用, 规则起付线)",
            output_fen=deductible_applied_fen,
            rule_id=rule.id,
        ),
        CalculationStep(
            name="可支付基数",
            input_values={
                "政策范围内费用": policy_scope_fen,
                "实际起付线": deductible_applied_fen,
            },
            formula="max(政策范围内费用 - 实际起付线, 0)",
            output_fen=payable_base_fen,
            rule_id=rule.id,
        ),
        CalculationStep(
            name="比例计算",
            input_values={
                "可支付基数": payable_base_fen,
                "支付比例": format(rule.reimbursement_rate, "f"),
            },
            formula="ROUND_HALF_UP(可支付基数 × 支付比例)",
            output_fen=uncapped_payment_fen,
            rule_id=rule.id,
        ),
        CalculationStep(
            name="限额修正",
            input_values={
                "未封顶支付额": uncapped_payment_fen,
                "年度限额": cap_input,
            },
            formula="未封顶支付额 - 基本医保支付",
            output_fen=cap_limited_fen,
            rule_id=rule.id,
        ),
        CalculationStep(
            name="基本医保支付",
            input_values={
                "未封顶支付额": uncapped_payment_fen,
                "年度限额": cap_input,
            },
            formula="min(未封顶支付额, 年度限额)",
            output_fen=basic_payment_fen,
            rule_id=rule.id,
        ),
    ]

    return CalculationResult(
        policy_scope_fen=policy_scope_fen,
        deductible_applied_fen=deductible_applied_fen,
        payable_base_fen=payable_base_fen,
        uncapped_payment_fen=uncapped_payment_fen,
        basic_payment_fen=basic_payment_fen,
        cap_limited_fen=cap_limited_fen,
        full_self_pay_fen=data.full_self_pay_fen,
        partial_first_self_pay_fen=data.partial_first_self_pay_fen,
        coinsurance_fen=coinsurance_fen,
        personal_total_fen=personal_total_fen,
        steps=steps,
        warnings=warnings,
    )
