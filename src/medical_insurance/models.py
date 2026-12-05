"""经 Pydantic 校验的领域模型。

金额字段统一使用整数“分”，避免浮点数在报销计算中产生分位误差。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SourceKind = Literal["fictional_demo", "official", "mixed"]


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


class HospitalLevel(StrEnum):
    primary = "primary"
    secondary = "secondary"
    tertiary = "tertiary"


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
    effective_from: date
    effective_to: date | None = None
    region_code: str = Field(min_length=1)
    region_name: str = Field(min_length=1)
    region_role: RegionRole
    policy_type: PolicyType
    source_url: str = ""
    retrieved_at: date
    version: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)
    summary: str = ""
    sections: list[PolicySection] = Field(min_length=1)
    interpretation: PolicyInterpretation | None = None

    @model_validator(mode="after")
    def validate_document_dates_and_anchors(self) -> PolicyDocument:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("失效日期不能早于生效日期")
        anchors = [section.anchor for section in self.sections]
        if len(anchors) != len(set(anchors)):
            raise ValueError("同一政策中的段落 anchor 必须唯一")
        return self


class PolicyRule(DomainModel):
    id: str = Field(min_length=1)
    source_document_id: str = Field(min_length=1)
    source_anchor: str = Field(min_length=1)
    insured_region_code: str = Field(min_length=1)
    treatment_region_code: str = Field(min_length=1)
    insurance_type: InsuranceType
    person_category: PersonCategory
    filing_type: FilingType
    hospital_level: HospitalLevel
    deductible_fen: int = Field(ge=0)
    reimbursement_rate: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    annual_cap_fen: int | None = Field(default=None, ge=0)
    effective_from: date
    effective_to: date | None = None
    version: str = Field(min_length=1)
    notes: str = ""

    @field_validator("reimbursement_rate", mode="before")
    @classmethod
    def reject_non_finite_rate(cls, value: object) -> object:
        if isinstance(value, float) and not value == value:
            raise ValueError("支付比例必须是有限数值")
        return value

    @model_validator(mode="after")
    def validate_rule_dates(self) -> PolicyRule:
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("规则失效日期不能早于生效日期")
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


class PolicyPackageInfo(DomainModel):
    name: str
    version: str
    data_updated_at: date
    source_kind: SourceKind
    regions: list[str]
    description: str = ""


class SearchUnit(DomainModel):
    document_id: str
    document_title: str
    document_number: str = ""
    issuer: str
    published_at: date
    effective_from: date
    effective_to: date | None = None
    region_code: str
    region_name: str
    region_role: RegionRole
    policy_type: PolicyType
    source_url: str = ""
    version: str
    tags: list[str] = Field(default_factory=list)
    summary: str = ""
    heading: str
    text: str
    anchor: str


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


class CalculationResult(DomainModel):
    policy_scope_fen: int
    deductible_applied_fen: int
    payable_base_fen: int
    uncapped_payment_fen: int
    basic_payment_fen: int
    cap_limited_fen: int
    full_self_pay_fen: int
    partial_first_self_pay_fen: int
    coinsurance_fen: int
    personal_total_fen: int
    steps: list[CalculationStep]
    warnings: list[str] = Field(default_factory=list)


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

