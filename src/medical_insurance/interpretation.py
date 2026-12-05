"""基于已校验结构化字段生成确定性的政策解读。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from pydantic import Field

from medical_insurance.models import (
    DomainModel,
    InterpretationPoint,
    PaymentTier,
    PolicyDocument,
    PolicyInterpretation,
    PolicyRule,
)

MISSING_COPY = "政策原文未说明"


class RelatedRule(DomainModel):
    """政策解读中可追溯的结构化规则摘要。"""

    rule_id: str = Field(min_length=1)
    source_anchor: str = Field(min_length=1)
    deductible_fen: int = Field(ge=0)
    reimbursement_rate: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        le=Decimal("1"),
    )
    payment_tiers: list[PaymentTier] = Field(default_factory=list)
    rate_adjustment_points: Decimal = Decimal("0")
    annual_cap_fen: int | None = Field(default=None, ge=0)
    effective_from: date
    effective_to: date | None = None
    version: str = Field(min_length=1)


class InterpretationView(DomainModel):
    """页面直接使用的四段式解读与规则依据。"""

    applicable_conditions: list[str] = Field(default_factory=list)
    filing_tips: list[str] = Field(default_factory=list)
    benefit_points: list[str] = Field(default_factory=list)
    cautions: list[str] = Field(default_factory=list)
    related_rules: list[RelatedRule] = Field(default_factory=list)


def _section_texts(points: Sequence[InterpretationPoint]) -> list[str]:
    if not points:
        return [MISSING_COPY]
    return [point.text for point in points]


def _rule_source_anchor(
    rule: PolicyRule,
    document: PolicyDocument,
    anchors: set[str],
) -> str | None:
    if (
        rule.source_document_id == document.id
        and rule.source_anchor in anchors
    ):
        return rule.source_anchor
    return next(
        (
            evidence.anchor
            for evidence in rule.evidence
            if evidence.document_id == document.id
            and evidence.anchor in anchors
        ),
        None,
    )


def render_interpretation(
    document: PolicyDocument,
    rules: Sequence[PolicyRule],
) -> InterpretationView:
    """将原文整理结果和同一文档中的规则转换为固定展示结构。"""

    interpretation = document.interpretation or PolicyInterpretation()
    anchors = {section.anchor for section in document.sections}
    related_rules = []
    for rule in rules:
        source_anchor = _rule_source_anchor(rule, document, anchors)
        if source_anchor is None:
            continue
        related_rules.append(
            RelatedRule(
                rule_id=rule.id,
                source_anchor=source_anchor,
                deductible_fen=rule.deductible_fen,
                reimbursement_rate=rule.reimbursement_rate,
                payment_tiers=rule.payment_tiers,
                rate_adjustment_points=rule.rate_adjustment_points,
                annual_cap_fen=rule.annual_cap_fen,
                effective_from=rule.effective_from,
                effective_to=rule.effective_to,
                version=rule.version,
            )
        )

    return InterpretationView(
        applicable_conditions=_section_texts(
            interpretation.applicable_conditions
        ),
        filing_tips=_section_texts(interpretation.filing_tips),
        benefit_points=_section_texts(interpretation.benefit_points),
        cautions=_section_texts(interpretation.cautions),
        related_rules=related_rules,
    )
