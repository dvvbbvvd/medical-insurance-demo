from datetime import date

from medical_insurance.search import PolicySearchService


def test_synonym_hit_and_region_union(make_search_units) -> None:
    service = PolicySearchService(make_search_units())
    results = service.search(
        "起付标准",
        insured_region_code="DEMO-A",
        treatment_region_code="DEMO-B",
        as_of=date(2026, 11, 29),
    )
    assert results[0].matched_terms
    assert {"参保地政策", "就医地政策"} <= {
        label for item in results for label in item.region_labels
    }
    assert all(len(item.excerpt) <= 160 for item in results)


def test_unmatched_query_returns_empty_list(make_search_units) -> None:
    service = PolicySearchService(make_search_units())
    assert service.search("完全不存在的词", as_of=date(2026, 11, 29)) == []
