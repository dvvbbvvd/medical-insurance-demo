"""经 Pydantic 校验的领域模型。

金额字段统一使用整数“分”，避免浮点数在报销计算中产生分位误差。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SourceKind = Literal["fictional_demo", "official", "mixed"]
EffectiveDateStatus = Literal["verified", "pending_verification"]


class DomainModel(BaseModel):
    """领域模型的共同配置。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PolicyType(StrEnum):
    filing = "filing"
    benefits = "benefits"
    settlement = "settlement"
    directory = "directory"
    emergency = "emergency"


class IntentLabel(StrEnum):
    filing = "filing"
    benefits = "benefits"
    settlement = "settlement"
    directory = "directory"
    emergency = "emergency"
    other = "other"


class RegionRole(StrEnum):
    insured = "insured"
    treatment = "treatment"
    both = "both"
    general = "general"


class RegionLevel(StrEnum):
    province = "province"
    city = "city"


class TreatmentScope(StrEnum):
    within_province = "within_province"
    cross_province = "cross_province"


class Region(DomainModel):
    code: str = Field(pattern=r"^\d{6}$")
    name: str = Field(min_length=1)
    level: RegionLevel
    parent_code: str | None = Field(default=None, pattern=r"^\d{6}$")
    aliases: list[str] = Field(default_factory=list)


class InsuranceType(StrEnum):
    employee = "employee"
    resident = "resident"


class PersonCategory(StrEnum):
    active_employee = "active_employee"
    retired_employee = "retired_employee"
    resident_adult = "resident_adult"
    resident_student = "resident_student"
    resident_child = "resident_child"


class FilingType(StrEnum):
    long_term = "long_term"
    referral = "referral"
    emergency = "emergency"
    none = "none"


class FilingScenario(StrEnum):
    long_term = "long_term"
    referral = "referral"
    emergency = "emergency"
    other_temporary = "other_temporary"
    unfiled = "unfiled"


class HospitalLevel(StrEnum):
    primary = "primary"
    secondary = "secondary"
    tertiary = "tertiary"
    all = "all"


class ReviewScope(StrEnum):
    hospital = "hospital"
    department = "department"


class DesignationKind(StrEnum):
    national_key_specialty = "national_key_specialty"
    provincial_key_specialty = "provincial_key_specialty"
    regional_medical_center = "regional_medical_center"
    government_recognized = "government_recognized"
    hospital_distinctive_center = "hospital_distinctive_center"
    hospital_feature_clinic = "hospital_feature_clinic"


class SplitName(StrEnum):
    train = "train"
    validation = "validation"
    test = "test"


class PolicySection(DomainModel):
    heading: str = Field(min_length=1)
    text: str = Field(min_length=1)
    anchor: str = Field(min_length=1)


class InterpretationPoint(DomainModel):
    text: str = Field(min_length=1)
    anchor: str = Field(min_length=1)


class PolicyInterpretation(DomainModel):
    applicable_conditions: list[InterpretationPoint] = Field(default_factory=list)
    filing_tips: list[InterpretationPoint] = Field(default_factory=list)
    benefit_points: list[InterpretationPoint] = Field(default_factory=list)
    cautions: list[InterpretationPoint] = Field(default_factory=list)


class PolicyDocument(DomainModel):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    document_number: str = ""
    issuer: str = Field(min_length=1)
    published_at: date
    effective_from: date | None = None
    effective_to: date | None = None
    effective_date_status: EffectiveDateStatus = "verified"
    region_code: str = Field(min_length=1)
    region_name: str = Field(min_length=1)
    region_codes: list[str] = Field(default_factory=list)
    region_role: RegionRole
    policy_type: PolicyType
    source_url: str = ""
    source_domain: str = ""
    source_checked_at: date | None = None
    source_status: Literal["official_gov", "official_public_institution"] | None = None
    evidence_checksum: str = ""
    coverage_note: str = ""
    retrieved_at: date
    version: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)
    summary: str = ""
    sections: list[PolicySection] = Field(min_length=1)
    interpretation: PolicyInterpretation | None = None

    @model_validator(mode="after")
    def validate_document_dates_and_anchors(self) -> PolicyDocument:
        if self.effective_date_status == "pending_verification":
            if self.effective_from is not None:
                raise ValueError("生效日期待核验的政策不能填写生效日期")
            if self.effective_to is not None:
                raise ValueError("生效日期待核验的政策不能填写失效日期")
        elif self.effective_from is None:
            raise ValueError("生效日期已核验的政策必须填写生效日期")
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("失效日期不能早于生效日期")
        if self.evidence_checksum and (
            len(self.evidence_checksum) != 64
            or any(character not in "0123456789abcdef" for character in self.evidence_checksum)
        ):
            raise ValueError("evidence_checksum 必须是 64 位小写十六进制 SHA-256")
        if not self.region_codes:
            self.region_codes = [self.region_code]
        elif self.region_code not in self.region_codes:
            self.region_codes.insert(0, self.region_code)
        anchors = [section.anchor for section in self.sections]
        if len(anchors) != len(set(anchors)):
            raise ValueError("同一政策中的段落 anchor 必须唯一")
        return self


def _validated_rate(value: object) -> object:
    if value is None:
        return None
    if isinstance(value, float) and not value == value:
        raise ValueError("支付比例必须是有限数值")
    if isinstance(value, Decimal) and not value.is_finite():
        raise ValueError("支付比例必须是有限数值")
    try:
        decimal_value = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("支付比例必须是有限数值") from exc
    if not decimal_value.is_finite():
        raise ValueError("支付比例必须是有限数值")
    return value


class PaymentTier(DomainModel):
    lower_fen: int = Field(ge=0)
    upper_fen: int | None = Field(default=None, ge=0)
    rate: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    label: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)

    _validate_rate = field_validator("rate", mode="before")(_validated_rate)

    @model_validator(mode="after")
    def validate_bounds(self) -> PaymentTier:
        if self.upper_fen is not None and self.upper_fen <= self.lower_fen:
            raise ValueError("支付段上限必须大于下限")
        return self


class PaymentLayer(DomainModel):
    """第一支付层限额以上的基金支付层。"""

    layer_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    lower_fen: int = Field(ge=0)
    upper_fen: int | None = Field(default=None, ge=0)
    rate: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    annual_limit_fen: int | None = Field(default=None, ge=0)
    evidence_ids: list[str] = Field(min_length=1)

    _validate_rate = field_validator("rate", mode="before")(_validated_rate)

    @model_validator(mode="after")
    def validate_bounds(self) -> PaymentLayer:
        if self.upper_fen is not None and self.upper_fen <= self.lower_fen:
            raise ValueError("附加支付层上限必须大于下限")
        return self


class TierSelection(StrEnum):
    """支付段比例的应用方式。"""

    progressive = "progressive"
    whole_bill = "whole_bill"


class TierBasis(StrEnum):
    """整笔适用一个比例时，用于命中档位的金额。"""

    payable_base = "payable_base"
    total_cost = "total_cost"


class RuleEvidence(DomainModel):
    evidence_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    anchor: str = Field(min_length=1)
    supports: list[str] = Field(min_length=1)
    quoted_text: str = Field(min_length=1)
    derivation: str = Field(min_length=1)
    checked_by: Literal["A", "B", "C", "D"]
    checked_at: date


class RuleGap(DomainModel):
    region_code: str = Field(pattern=r"^\d{6}$")
    policy_document_ids: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    missing_conditions: list[str] = Field(default_factory=list)
    explanation: str = Field(min_length=1)
    insurance_type: InsuranceType | None = None
    person_category: PersonCategory | None = None
    hospital_level: HospitalLevel | None = None
    treatment_scope: TreatmentScope | None = None
    filing_scenario: FilingScenario | None = None


class CoverageRegion(DomainModel):
    region_code: str = Field(pattern=r"^\d{6}$")
    status: Literal["computable", "gap", "policy_only"]
    policy_searchable: bool
    rule_status: Literal["computable", "gap", "policy_only"]
    hospital_status: Literal["recommendable", "gap", "missing"]


class PolicyCoverage(DomainModel):
    data_checked_at: date
    regions: list[CoverageRegion]
    rule_gaps: list[RuleGap] = Field(default_factory=list)


class PolicyRule(DomainModel):
    """Evidence-backed reimbursement rule with the legacy v1 fields retained.

    The legacy fields keep existing fixtures and imports readable while later
    worker tasks migrate all callsites. New product rules use the canonical
    fields and are required to carry field-level evidence.
    """

    id: str = Field(min_length=1)
    insurance_type: InsuranceType
    person_category: PersonCategory
    hospital_level: HospitalLevel
    deductible_fen: int = Field(ge=0)
    effective_from: date
    effective_to: date | None = None
    version: str = Field(min_length=1)
    notes: str = ""
    hospitalization_sequence_min: int = Field(default=1, ge=1)
    hospitalization_sequence_max: int | None = Field(default=None, ge=1)

    region_code: str = ""
    treatment_scope: TreatmentScope = TreatmentScope.cross_province
    filing_scenario: FilingScenario | None = None
    pre_fund_self_pay_rate: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        le=Decimal("1"),
    )
    rate_adjustment_points: Decimal = Decimal("0")
    payment_tiers: list[PaymentTier] = Field(default_factory=list)
    tier_selection: TierSelection = TierSelection.progressive
    tier_basis: TierBasis = TierBasis.payable_base
    annual_limit_fen: int | None = Field(default=None, ge=0)
    annual_limit_scope: str | None = None
    calculation_component: str = "basic_fund"
    age_min: int | None = Field(default=None, ge=0, le=150)
    age_max: int | None = Field(default=None, ge=0, le=150)
    contribution_tier: str | None = Field(default=None, min_length=1)
    retirement_batch: str | None = Field(default=None, min_length=1)
    hospital_subtype: str | None = Field(default=None, min_length=1)
    secondary_payments: list[PaymentLayer] = Field(default_factory=list)
    evidence: list[RuleEvidence] = Field(default_factory=list)
    required_inputs: list[str] = Field(default_factory=list)

    # Transitional fields for files imported before the v2 schema.
    source_document_id: str = ""
    source_anchor: str = ""
    insured_region_code: str = ""
    treatment_region_code: str = ""
    filing_type: FilingType | None = None
    reimbursement_rate: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        le=Decimal("1"),
    )
    annual_cap_fen: int | None = Field(default=None, ge=0)

    _validate_pre_fund_rate = field_validator(
        "pre_fund_self_pay_rate",
        mode="before",
    )(_validated_rate)
    _validate_legacy_rate = field_validator(
        "reimbursement_rate",
        mode="before",
    )(_validated_rate)
    _validate_adjustment = field_validator(
        "rate_adjustment_points",
        mode="before",
    )(_validated_rate)

    @model_validator(mode="after")
    def validate_rule(self) -> PolicyRule:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("规则失效日期不能早于生效日期")
        if (
            self.hospitalization_sequence_max is not None
            and self.hospitalization_sequence_max < self.hospitalization_sequence_min
        ):
            raise ValueError("住院次数上限不能小于下限")
        if not self.rate_adjustment_points.is_finite():
            raise ValueError("支付比例调整必须是有限数值")
        if (
            self.age_min is not None
            and self.age_max is not None
            and self.age_max < self.age_min
        ):
            raise ValueError("年龄上限不能小于年龄下限")

        if not self.payment_tiers and not self.secondary_payments:
            return self

        if not self.evidence:
            raise ValueError("规则必须包含证据")

        evidence_ids = [item.evidence_id for item in self.evidence]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("证据 ID 必须唯一")

        known_evidence_ids = set(evidence_ids)
        referenced_evidence_ids = {
            evidence_id
            for payment in [*self.payment_tiers, *self.secondary_payments]
            for evidence_id in payment.evidence_ids
        }
        unknown_references = referenced_evidence_ids - known_evidence_ids
        if unknown_references:
            raise ValueError(
                "支付段引用了不存在的证据："
                + "、".join(sorted(unknown_references))
            )

        if self.payment_tiers:
            previous_upper = 0
            for index, tier in enumerate(self.payment_tiers):
                expected_lower = 0 if index == 0 else previous_upper
                if tier.lower_fen != expected_lower:
                    raise ValueError("支付段必须连续、升序且不重叠")
                previous_upper = tier.upper_fen
                if index < len(self.payment_tiers) - 1 and previous_upper is None:
                    raise ValueError("只有最后一个支付段可以不设上限")

        previous_upper = None
        for index, layer in enumerate(self.secondary_payments):
            if previous_upper is not None and layer.lower_fen != previous_upper:
                raise ValueError("附加支付层必须连续、升序且不重叠")
            previous_upper = layer.upper_fen
            if (
                index < len(self.secondary_payments) - 1
                and previous_upper is None
            ):
                raise ValueError("只有最后一个附加支付层可以不设上限")

        supported_fields = {
            supported
            for item in self.evidence
            for supported in item.supports
        }
        required_supports = {
            "deductible_fen",
            *(f"payment_tiers[{index}].rate" for index in range(len(self.payment_tiers))),
            *(
                f"secondary_payments[{index}].lower_fen"
                for index in range(len(self.secondary_payments))
            ),
            *(
                f"secondary_payments[{index}].rate"
                for index in range(len(self.secondary_payments))
            ),
        }
        if self.pre_fund_self_pay_rate is not None:
            required_supports.add("pre_fund_self_pay_rate")
        if self.rate_adjustment_points != 0:
            required_supports.add("rate_adjustment_points")
        if self.annual_limit_fen is not None:
            required_supports.add("annual_limit_fen")
            required_supports.add("annual_limit_scope")
        if self.tier_basis is TierBasis.total_cost:
            required_supports.add("tier_basis")
        for index, layer in enumerate(self.secondary_payments):
            if layer.upper_fen is not None:
                required_supports.add(
                    f"secondary_payments[{index}].upper_fen"
                )
            if layer.annual_limit_fen is not None:
                required_supports.add(
                    f"secondary_payments[{index}].annual_limit_fen"
                )
        missing_supports = required_supports - supported_fields
        if missing_supports:
            raise ValueError(
                "金额相关字段缺少证据支持："
                + "、".join(sorted(missing_supports))
            )
        return self


class PolicyPackageManifest(DomainModel):
    name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    data_updated_at: date
    source_kind: SourceKind
    regions: list[str] = Field(min_length=1)
    description: str = ""


class PolicyPackage(DomainModel):
    manifest: PolicyPackageManifest
    documents: list[PolicyDocument]
    rules: list[PolicyRule]
    regions: list[Region] = Field(default_factory=list)
    rule_gaps: list[RuleGap] = Field(default_factory=list)
    data_checked_at: date | None = None


class PolicyPackageInfo(DomainModel):
    name: str
    version: str
    data_updated_at: date
    data_checked_at: date | None = None
    source_kind: SourceKind
    regions: list[str]
    description: str = ""


class SearchUnit(DomainModel):
    document_id: str
    document_title: str
    document_number: str = ""
    issuer: str
    published_at: date
    effective_from: date | None = None
    effective_to: date | None = None
    effective_date_status: EffectiveDateStatus = "verified"
    region_code: str
    region_name: str
    region_codes: list[str] = Field(default_factory=list)
    region_role: RegionRole
    policy_type: PolicyType
    source_url: str = ""
    version: str
    tags: list[str] = Field(default_factory=list)
    summary: str = ""
    heading: str
    text: str
    anchor: str

    @model_validator(mode="after")
    def include_own_region(self) -> SearchUnit:
        if self.effective_date_status == "pending_verification":
            if self.effective_from is not None:
                raise ValueError("生效日期待核验的检索单元不能填写生效日期")
            if self.effective_to is not None:
                raise ValueError("生效日期待核验的检索单元不能填写失效日期")
        elif self.effective_from is None:
            raise ValueError("生效日期已核验的检索单元必须填写生效日期")
        if not self.region_codes:
            self.region_codes = [self.region_code]
        elif self.region_code not in self.region_codes:
            self.region_codes.insert(0, self.region_code)
        return self


class CalculationInput(DomainModel):
    insured_region_code: str = Field(min_length=1)
    treatment_region_code: str = Field(min_length=1)
    insurance_type: InsuranceType
    person_category: PersonCategory
    filing_type: FilingType
    hospital_level: HospitalLevel
    settlement_date: date
    total_cost_fen: int
    full_self_pay_fen: int
    partial_first_self_pay_fen: int
    remaining_cap_fen: int | None = None
    hospitalization_sequence: int = Field(default=1, ge=1)
    age: int | None = Field(default=None, ge=0, le=150)
    contribution_tier: str | None = Field(default=None, min_length=1)
    retirement_batch: str | None = Field(default=None, min_length=1)
    hospital_subtype: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def validate_amounts(self) -> CalculationInput:
        amounts = {
            "医疗总费用": self.total_cost_fen,
            "目录外全自费": self.full_self_pay_fen,
            "乙类先自付": self.partial_first_self_pay_fen,
            "本年度剩余限额": self.remaining_cap_fen,
        }
        for name, amount in amounts.items():
            if amount is not None and amount < 0:
                raise ValueError(f"{name}不能为负")
        if self.full_self_pay_fen + self.partial_first_self_pay_fen > self.total_cost_fen:
            raise ValueError("两类自付合计不能超过医疗总费用")
        return self


class CalculationStep(DomainModel):
    name: str
    input_values: dict[str, int | str] = Field(default_factory=dict)
    formula: str
    output_fen: int | None = None
    rule_id: str
    evidence_ids: list[str] = Field(default_factory=list)


class TierCalculation(DomainModel):
    label: str
    lower_fen: int = Field(ge=0)
    upper_fen: int | None = Field(default=None, ge=0)
    amount_fen: int = Field(ge=0)
    original_rate: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    rate_adjustment_points: Decimal
    effective_rate: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    payment_fen: int = Field(ge=0)
    evidence_ids: list[str] = Field(default_factory=list)


class CalculationResult(DomainModel):
    policy_scope_fen: int
    pre_fund_self_pay_fen: int = 0
    deductible_applied_fen: int
    payable_base_fen: int
    uncapped_payment_fen: int
    primary_payment_fen: int = Field(default=0, ge=0)
    secondary_payment_fen: int = Field(default=0, ge=0)
    basic_payment_fen: int
    cap_limited_fen: int
    annual_limit_applied_fen: int | None = None
    full_self_pay_fen: int
    partial_first_self_pay_fen: int
    coinsurance_fen: int
    personal_total_fen: int
    steps: list[CalculationStep]
    tier_breakdown: list[TierCalculation] = Field(default_factory=list)
    effective_rate_notes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CandidateCalculation(DomainModel):
    """一条合法候选规则及其完整测算快照。"""

    rule_id: str = Field(min_length=1)
    rule: PolicyRule
    result: CalculationResult
    conditions: dict[str, str | int | None] = Field(default_factory=dict)


class ReimbursementRange(DomainModel):
    """仅由未确定细分条件形成的基金支付与个人负担范围。"""

    candidate_results: list[CandidateCalculation]
    fund_payment_min_fen: int = Field(ge=0)
    fund_payment_max_fen: int = Field(ge=0)
    personal_total_min_fen: int = Field(ge=0)
    personal_total_max_fen: int = Field(ge=0)
    missing_conditions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_range(self) -> ReimbursementRange:
        if not self.candidate_results:
            raise ValueError("候选结果不能为空")
        if self.fund_payment_min_fen > self.fund_payment_max_fen:
            raise ValueError("基金支付范围上下界顺序错误")
        if self.personal_total_min_fen > self.personal_total_max_fen:
            raise ValueError("个人负担范围上下界顺序错误")

        rule_ids = [candidate.rule_id for candidate in self.candidate_results]
        if len(rule_ids) != len(set(rule_ids)):
            raise ValueError("候选结果中的规则 ID 必须唯一")

        candidate_fund_payments = [
            candidate.result.basic_payment_fen
            for candidate in self.candidate_results
        ]
        candidate_personal_totals = [
            candidate.result.personal_total_fen
            for candidate in self.candidate_results
        ]
        if self.fund_payment_min_fen != min(candidate_fund_payments):
            raise ValueError("基金支付下限与候选结果不一致")
        if self.fund_payment_max_fen != max(candidate_fund_payments):
            raise ValueError("基金支付上限与候选结果不一致")
        if self.personal_total_min_fen != min(candidate_personal_totals):
            raise ValueError("个人负担下限与候选结果不一致")
        if self.personal_total_max_fen != max(candidate_personal_totals):
            raise ValueError("个人负担上限与候选结果不一致")
        for candidate in self.candidate_results:
            medical_total_fen = (
                candidate.result.policy_scope_fen
                + candidate.result.full_self_pay_fen
                + candidate.result.partial_first_self_pay_fen
            )
            if candidate.result.personal_total_fen > medical_total_fen:
                raise ValueError("个人负担不能超过医疗总费用")
        return self


class RoughReimbursementEstimate(DomainModel):
    """政策参数不足时，用于课程展示的简化基金支付范围。"""

    policy_scope_fen: int = Field(ge=0)
    fund_payment_min_fen: int = Field(ge=0)
    fund_payment_max_fen: int = Field(ge=0)
    personal_total_min_fen: int = Field(ge=0)
    personal_total_max_fen: int = Field(ge=0)
    fund_rate_min: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    fund_rate_max: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_rough_range(self) -> RoughReimbursementEstimate:
        if self.fund_rate_min > self.fund_rate_max:
            raise ValueError("基金支付比例范围上下界顺序错误")
        if self.fund_payment_min_fen > self.fund_payment_max_fen:
            raise ValueError("基金支付范围上下界顺序错误")
        if self.personal_total_min_fen > self.personal_total_max_fen:
            raise ValueError("个人负担范围上下界顺序错误")
        if self.fund_payment_max_fen > self.policy_scope_fen:
            raise ValueError("基金支付上限不能超过政策范围内费用")
        return self


HistoryResult = (
    CalculationResult
    | ReimbursementRange
    | RoughReimbursementEstimate
)


class IntentSample(DomainModel):
    sample_id: str = Field(min_length=1)
    question: str = Field(min_length=1)
    normalized_question: str = ""
    template_key: str = ""
    intent_label: IntentLabel
    label_note: str = ""
    source: Literal["self_written", "course_demo", "public_example"]
    annotator: Literal["A", "B", "C", "D"]
    reviewed: bool
    split: SplitName | None = None


class IntentPrediction(DomainModel):
    intent: IntentLabel
    confidence: float = Field(ge=0.0, le=1.0)
    method: Literal["model", "keyword", "manual", "fallback"]
    model_version: str
    evidence: list[str] = Field(default_factory=list)
    tokens: list[str] = Field(default_factory=list)
    probabilities: dict[str, float] = Field(default_factory=dict)


def _validate_http_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("证据链接必须是 HTTP(S) 地址")
    return value


class SourceEvidence(DomainModel):
    source_id: str = Field(min_length=1)
    institution: str = Field(min_length=1)
    url: str = Field(min_length=1)
    title: str = Field(min_length=1)
    published_at: date | None = None
    checked_at: date

    _validate_url = field_validator("url")(_validate_http_url)


class SpecialtyEvidence(DomainModel):
    department_code: str = Field(min_length=1)
    department_name: str = Field(min_length=1)
    designation: DesignationKind
    strength_summary: str = ""
    focus_terms: list[str] = Field(default_factory=list)
    source: SourceEvidence

    @model_validator(mode="after")
    def validate_hospital_reported_strength(self) -> SpecialtyEvidence:
        if self.designation in {
            DesignationKind.hospital_distinctive_center,
            DesignationKind.hospital_feature_clinic,
        } and not self.strength_summary:
            raise ValueError("医院官网自述优势必须填写优势摘要")
        return self


class DoctorEvidence(DomainModel):
    doctor_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    professional_title: str = Field(min_length=1)
    department_code: str = Field(min_length=1)
    specialty: str = Field(min_length=1)
    official_profile_url: str = Field(min_length=1)
    source_checked_at: date

    _validate_profile_url = field_validator("official_profile_url")(_validate_http_url)


class ReviewEvidence(DomainModel):
    platform: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    rating: Decimal
    rating_scale: Decimal = Field(gt=Decimal("0"))
    review_count: int = Field(gt=0)
    collected_at: date
    scope: ReviewScope
    department_code: str | None = None

    _validate_review_url = field_validator("source_url")(_validate_http_url)

    @model_validator(mode="after")
    def validate_rating_and_scope(self) -> ReviewEvidence:
        if not self.rating.is_finite() or self.rating < 0:
            raise ValueError("评价分值必须是有限的非负数")
        if not self.rating_scale.is_finite():
            raise ValueError("评分量程必须是有限数值")
        if self.rating > self.rating_scale:
            raise ValueError("评价分值不能超过评分量程")
        if self.scope is ReviewScope.department and not self.department_code:
            raise ValueError("科室评价必须填写科室代码")
        if self.scope is ReviewScope.hospital:
            self.department_code = None
        return self


class HospitalEvidence(DomainModel):
    hospital_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    city_code: str = Field(pattern=r"^\d{6}$")
    address: str = Field(min_length=1)
    hospital_level: HospitalLevel
    emergency_department: bool
    official_site_url: str = Field(min_length=1)
    grade_sources: list[SourceEvidence] = Field(min_length=1)
    specialties: list[SpecialtyEvidence] = Field(default_factory=list)
    doctors: list[DoctorEvidence] = Field(default_factory=list)
    reviews: list[ReviewEvidence] = Field(default_factory=list)
    checked_at: date
    next_review_at: date

    _validate_site_url = field_validator("official_site_url")(_validate_http_url)

    @model_validator(mode="after")
    def validate_evidence_integrity(self) -> HospitalEvidence:
        if self.hospital_level is HospitalLevel.all:
            raise ValueError("医院证据必须填写具体医院等级")
        if self.next_review_at < self.checked_at:
            raise ValueError("复查日期不能早于核验日期")

        doctor_ids = [doctor.doctor_id for doctor in self.doctors]
        if len(doctor_ids) != len(set(doctor_ids)):
            raise ValueError("医生 ID 必须唯一")
        specialty_keys = [
            (item.department_code, item.designation, str(item.source.url))
            for item in self.specialties
        ]
        if len(specialty_keys) != len(set(specialty_keys)):
            raise ValueError("同一科室、证据类型和 URL 不能重复")
        source_ids = [
            *(source.source_id for source in self.grade_sources),
            *(item.source.source_id for item in self.specialties),
        ]
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("来源 ID 必须唯一")

        review_keys = [
            (review.platform, review.scope, review.department_code)
            for review in self.reviews
        ]
        if len(review_keys) != len(set(review_keys)):
            raise ValueError("同一平台和评价范围只能有一条评价记录")
        return self


class ReviewSourceConfig(DomainModel):
    minimum_review_count: int = Field(ge=1)
    prior_weight: Decimal = Field(gt=Decimal("0"))
    prior_mean: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    half_life_days: int = Field(gt=0)
    allowed_platforms: list[str] = Field(min_length=1)


class HospitalScore(DomainModel):
    """医院证据分；缺失维度保持 None，不用零分或满分代替。"""

    distinctive_match_level: Literal["symptom", "department", "doctor", "none"]
    official_points: int | None = Field(default=None, ge=0, le=45)
    doctor_points: int | None = Field(default=None, ge=0, le=30)
    review_points: float | None = Field(default=None, ge=0, le=25)
    total_or_comparable_points: float | None = Field(default=None, ge=0, le=100)
    official_status: Literal["sufficient", "insufficient"]
    doctor_status: Literal["sufficient", "insufficient"]
    review_status: Literal["sufficient", "insufficient"]
    reasons: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)

