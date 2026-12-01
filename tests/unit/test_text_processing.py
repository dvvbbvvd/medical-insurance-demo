from medical_insurance.text_processing import normalize_text, tokenize


def test_normalize_text_applies_width_and_whitespace_rules() -> None:
    assert normalize_text(" 异地　就医，起付线Ａ ") == "异地就医起付线a"


def test_tokenize_maps_domain_synonyms() -> None:
    tokens = tokenize("起付标准和最高支付限额")
    assert "起付线" in tokens
    assert "年度限额" in tokens
