from medical_insurance.intent_baseline import classify_keyword


def test_keyword_baseline_covers_six_labels() -> None:
    cases = {
        "异地就医备案要什么材料": "filing",
        "异地住院起付线是多少": "benefits",
        "可以直接结算吗": "settlement",
        "这个药在医保目录里吗": "directory",
        "突发病情需要急诊抢救": "emergency",
        "你好": "other",
    }
    for question, expected in cases.items():
        prediction = classify_keyword(question)
        assert prediction.intent.value == expected
        assert prediction.method == "keyword"
        assert prediction.model_version == "keyword-baseline-v1"
        assert 0.0 <= prediction.confidence <= 1.0


def test_emergency_has_fixed_tie_priority() -> None:
    assert classify_keyword("急诊备案").intent.value == "emergency"


def test_keyword_prediction_exposes_stable_evidence() -> None:
    prediction = classify_keyword("起付标准和起付线各是多少")

    assert prediction.intent.value == "benefits"
    assert prediction.confidence == 1.0
    assert prediction.evidence == ["起付标准", "起付线"]
    assert prediction.tokens

    no_hit = classify_keyword("今天天气不错")
    assert no_hit.intent.value == "other"
    assert no_hit.confidence == 0.0
    assert no_hit.evidence == []
