"""本地病情到科室的确定性映射。"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from medical_insurance.text_processing import normalize_text


class DepartmentDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    code: str = Field(min_length=1)
    label: str = Field(min_length=1)
    terms: list[str] = Field(min_length=1)


class DepartmentCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    departments: list[DepartmentDefinition] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_department_codes(self) -> DepartmentCatalog:
        codes = [department.code for department in self.departments]
        if len(codes) != len(set(codes)):
            raise ValueError("科室代码必须唯一")
        return self


class DepartmentMapping(BaseModel):
    """不保留原始病情文本，避免后续误写日志或历史记录。"""

    model_config = ConfigDict(extra="forbid")

    status: Literal["mapped", "ambiguous", "unmapped"]
    codes: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    matched_terms: list[str] = Field(default_factory=list)


class DepartmentMapper:
    def __init__(self, catalog: DepartmentCatalog) -> None:
        self._departments = catalog.departments

    @classmethod
    def from_file(cls, path: Path) -> DepartmentMapper:
        catalog = DepartmentCatalog.model_validate_json(
            Path(path).read_text(encoding="utf-8")
        )
        return cls(catalog)

    def map(self, description: str) -> DepartmentMapping:
        normalized = normalize_text(description)
        codes: list[str] = []
        labels: list[str] = []
        matched_terms: list[str] = []

        for department in self._departments:
            department_terms = [
                term
                for term in department.terms
                if normalize_text(term) in normalized
            ]
            if not department_terms:
                continue
            codes.append(department.code)
            labels.append(department.label)
            matched_terms.extend(
                term
                for term in department_terms
                if term not in matched_terms
            )

        if len(codes) == 1:
            status: Literal["mapped", "ambiguous", "unmapped"] = "mapped"
        elif len(codes) > 1:
            status = "ambiguous"
        else:
            status = "unmapped"
        return DepartmentMapping(
            status=status,
            codes=codes,
            labels=labels,
            matched_terms=matched_terms,
        )


__all__ = [
    "DepartmentCatalog",
    "DepartmentDefinition",
    "DepartmentMapper",
    "DepartmentMapping",
]
