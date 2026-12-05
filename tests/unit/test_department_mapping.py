from pathlib import Path

from medical_insurance.recommendation import DepartmentMapper

MAP = Path("data/catalog/symptom_department_map.json")


def test_chest_discomfort_maps_to_cardiology() -> None:
    result = DepartmentMapper.from_file(MAP).map("最近胸闷心慌")

    assert result.status == "mapped"
    assert result.codes == ["cardiology"]
    assert result.labels == ["心血管内科"]
    assert result.matched_terms == ["胸闷", "心慌"]
    assert "最近胸闷心慌" not in result.model_dump_json()


def test_dizziness_requires_an_explicit_department() -> None:
    result = DepartmentMapper.from_file(MAP).map("最近头晕")

    assert result.status == "ambiguous"
    assert result.codes == ["neurology", "otolaryngology"]
    assert result.matched_terms == ["头晕"]


def test_unmapped_description_requires_manual_department() -> None:
    result = DepartmentMapper.from_file(MAP).map("想做一次常规咨询")

    assert result.status == "unmapped"
    assert result.codes == []
    assert result.matched_terms == []
