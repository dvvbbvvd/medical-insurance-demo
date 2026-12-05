"""省级与城市地区目录，以及异地就医结算范围判断。"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, TypeAdapter

from medical_insurance.models import Region, RegionLevel, TreatmentScope


class RegionFile(BaseModel):
    regions: list[Region]


class RegionCatalog:
    """不可变的地区目录。"""

    def __init__(self, regions: list[Region]) -> None:
        self._regions = {region.code: region for region in regions}
        if len(self._regions) != len(regions):
            raise ValueError("地区代码必须唯一")

        self._children: dict[str, set[str]] = {}
        for region in regions:
            if region.level is RegionLevel.city:
                if region.parent_code is None:
                    raise ValueError(f"城市 {region.code} 缺少省级父级")
                parent = self._regions.get(region.parent_code)
                if parent is None or parent.level is not RegionLevel.province:
                    raise ValueError(f"城市 {region.code} 的父级必须存在且为省级")
                self._children.setdefault(region.parent_code, set()).add(region.code)

    @classmethod
    def from_file(cls, path: Path) -> RegionCatalog:
        path = Path(path)
        payload = RegionFile.model_validate_json(path.read_text(encoding="utf-8"))
        return cls(payload.regions)

    def all(self) -> list[Region]:
        return list(self._regions.values())

    def get(self, code: str) -> Region:
        try:
            return self._regions[code]
        except KeyError:
            raise KeyError(f"未收录地区代码：{code}") from None

    def search_codes(self, selected_code: str) -> frozenset[str]:
        region = self.get(selected_code)
        if region.level is RegionLevel.province:
            return frozenset({region.code, *self._children.get(region.code, set())})
        assert region.parent_code is not None
        return frozenset({region.code, region.parent_code})

    def settlement_scope(
        self, insured_city_code: str, treatment_city_code: str
    ) -> TreatmentScope:
        insured = self.get(insured_city_code)
        treatment = self.get(treatment_city_code)
        insured_province = insured.parent_code or insured.code
        treatment_province = treatment.parent_code or treatment.code
        if insured_province == treatment_province:
            return TreatmentScope.within_province
        return TreatmentScope.cross_province


__all__ = [
    "Region",
    "RegionCatalog",
    "RegionLevel",
    "TreatmentScope",
    "TypeAdapter",
]
