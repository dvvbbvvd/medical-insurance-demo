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


def test_city_search_includes_province_policy(
    region_catalog,
    make_search_unit,
) -> None:
    city = make_search_unit(region_code="440100", region_codes=["440100"])
    province = make_search_unit(region_code="440000", region_codes=["440000"])
    service = PolicySearchService([city, province], region_catalog)

    ids = {
        result.document_id
        for result in service.search("异地就医", insured_region_code="440100")
    }

    assert ids == {city.document_id, province.document_id}


def test_guangdong_does_not_return_zhejiang(
    region_catalog,
    make_search_unit,
) -> None:
    zhejiang = make_search_unit(region_code="330000", region_codes=["330000"])
    service = PolicySearchService([zhejiang], region_catalog)

    assert service.search("异地就医", insured_region_code="440000") == []
