from pathlib import Path

from medical_insurance.emergency import EmergencyDetector

EMERGENCY = Path("data/catalog/emergency_terms.json")


def test_emergency_detection_returns_exact_guidance() -> None:
    signal = EmergencyDetector.from_file(EMERGENCY).detect("突然持续胸痛并且呼吸困难")

    assert signal.is_emergency is True
    assert signal.matched_terms == ["持续胸痛", "呼吸困难"]
    assert signal.guidance == "请立即拨打 120 或前往最近的急诊科"
    assert "突然持续胸痛并且呼吸困难" not in signal.model_dump_json()


def test_child_seizure_adds_special_population_warning() -> None:
    signal = EmergencyDetector.from_file(EMERGENCY).detect("孩子抽搐")

    assert signal.is_emergency is True
    assert "儿童" in signal.special_populations


def test_ordinary_condition_is_not_marked_as_emergency() -> None:
    signal = EmergencyDetector.from_file(EMERGENCY).detect("最近轻微咳嗽")

    assert signal.is_emergency is False
    assert signal.matched_terms == []
    assert signal.guidance == ""
