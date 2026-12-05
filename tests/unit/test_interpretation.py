from medical_insurance.interpretation import render_interpretation
from medical_insurance.models import (
    InterpretationPoint,
    PaymentTier,
    PolicyInterpretation,
    RuleEvidence,
)


def test_empty_sections_use_exact_missing_copy(make_document) -> None:
    view = render_interpretation(make_document(empty_interpretation=True), [])

    assert view.applicable_conditions == ["政策原文未说明"]
    assert view.filing_tips == ["政策原文未说明"]
    assert view.benefit_points == ["政策原文未说明"]
    assert view.cautions == ["政策原文未说明"]


def test_related_rules_are_traceable(make_document, make_rule) -> None:
    document = make_document()
    view = render_interpretation(
        document,
        [make_rule(source_document_id=document.id)],
    )

    assert view.related_rules[0].rule_id == make_rule().id
    assert view.related_rules[0].source_anchor in {
        section.anchor for section in document.sections
    }


def test_canonical_rule_uses_evidence_as_traceable_source(
    make_document,
    make_rule,
) -> None:
    document = make_document()
    rule = make_rule(
        source_document_id="",
        source_anchor="",
        evidence=[
            RuleEvidence(
                evidence_id="deductible",
                document_id=document.id,
                anchor="filing-long-term",
                supports=["deductible_fen"],
                quoted_text="具体材料以演示政策为准",
                derivation="测试夹具",
                checked_by="A",
                checked_at="2026-12-05",
            )
        ],
    )

    view = render_interpretation(document, [rule])

    assert view.related_rules[0].rule_id == rule.id
    assert view.related_rules[0].source_anchor == "filing-long-term"


def test_validated_points_keep_their_fixed_sections(make_document) -> None:
    document = make_document(
        interpretation=PolicyInterpretation(
            applicable_conditions=[
                InterpretationPoint(text="仅限长期居住人员。", anchor="filing-long-term")
            ],
            filing_tips=[
                InterpretationPoint(text="先完成备案再就医。", anchor="filing-long-term")
            ],
            benefit_points=[
                InterpretationPoint(text="按规则享受待遇。", anchor="filing-long-term")
            ],
            cautions=[
                InterpretationPoint(text="以结算时有效政策为准。", anchor="filing-long-term")
            ],
        )
    )

    view = render_interpretation(document, [])

    assert view.applicable_conditions == ["仅限长期居住人员。"]
    assert view.filing_tips == ["先完成备案再就医。"]
    assert view.benefit_points == ["按规则享受待遇。"]
    assert view.cautions == ["以结算时有效政策为准。"]


def test_related_rules_exclude_other_documents_and_unknown_anchors(
    make_document, make_rule
) -> None:
    document = make_document()
    included = make_rule(id="included", source_document_id=document.id)
    other_document = make_rule(id="other-document", source_document_id="other")
    unknown_anchor = make_rule(id="unknown-anchor", source_anchor="missing")

    view = render_interpretation(
        document,
        [included, other_document, unknown_anchor],
    )

    assert [rule.rule_id for rule in view.related_rules] == ["included"]


def test_structural_rule_values_are_preserved(make_document, make_rule) -> None:
    document = make_document()
    rule = make_rule(
        deductible_fen=12_345,
        reimbursement_rate="0.6789",
        annual_cap_fen=98_765,
        version="2.1.0",
    )

    related = render_interpretation(document, [rule]).related_rules[0]

    assert related.deductible_fen == 12_345
    assert str(related.reimbursement_rate) == "0.6789"
    assert related.annual_cap_fen == 98_765
    assert related.version == "2.1.0"


def test_tiered_rule_without_legacy_rate_is_preserved(
    make_document, make_rule
) -> None:
    document = make_document()
    tier = PaymentTier(
        lower_fen=0,
        upper_fen=None,
        rate="0.85",
        label="支付段",
        evidence_ids=["tier-rate"],
    )
    rule = make_rule(
        reimbursement_rate=None,
        payment_tiers=[tier],
        evidence=[
            RuleEvidence(
                evidence_id="deductible",
                document_id=document.id,
                anchor="filing-long-term",
                supports=["deductible_fen"],
                quoted_text="起付线",
                derivation="原文直接映射",
                checked_by="A",
                checked_at="2026-12-05",
            ),
            RuleEvidence(
                evidence_id="tier-rate",
                document_id=document.id,
                anchor="filing-long-term",
                supports=["payment_tiers[0].rate"],
                quoted_text="支付比例为85%",
                derivation="原文直接映射",
                checked_by="A",
                checked_at="2026-12-05",
            ),
        ],
    )

    related = render_interpretation(document, [rule]).related_rules[0]

    assert related.reimbursement_rate is None
    assert str(related.payment_tiers[0].rate) == "0.85"
