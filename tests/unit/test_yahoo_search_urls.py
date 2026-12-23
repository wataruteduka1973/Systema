"""Yahoo search URLs carry the keyword in the path (the ?p= form now answers 301 since 2026-12)."""

from urllib.parse import parse_qs, urlsplit

from Main.infrastructure.marketplaces.yahoo import YahooMarketplaceProvider


class _Page:
    text = "<html></html>"


def _requested_urls(search: str, keyword: str) -> list[str]:
    urls: list[str] = []

    def fetch(url, headers):
        urls.append(url)
        return _Page()

    provider = YahooMarketplaceProvider(fetch=fetch, extract=lambda html: [])
    getattr(provider, search)(keyword)
    return urls


def test_closed_search_puts_the_encoded_keyword_in_the_path():
    urls = _requested_urls("search_closed", "カメラ　1/12 C#")

    assert [urlsplit(url).path for url in urls] == [
        "/closedsearch/closedsearch/%E3%82%AB%E3%83%A1%E3%83%A9%201%2F12%20C%23"
    ] * 2
    queries = [parse_qs(urlsplit(url).query) for url in urls]
    assert [query["b"] for query in queries] == [["1"], ["101"]]
    assert all("p" not in query for query in queries)
    assert queries[0]["va"] == ["カメラ 1/12 C#"]
    assert queries[0]["n"] == ["100"] and queries[0]["select"] == ["6"]


def test_current_search_uses_the_all_category_path():
    urls = _requested_urls("search_current", "ミラーレス")

    assert {urlsplit(url).path for url in urls} == {
        "/search/search/%E3%83%9F%E3%83%A9%E3%83%BC%E3%83%AC%E3%82%B9/0"
    }
    queries = [parse_qs(urlsplit(url).query) for url in urls]
    assert [query["b"] for query in queries] == [["1"], ["101"]]
    assert all("p" not in query and "auccat" not in query for query in queries)
    assert queries[0]["f"] == ["0:1"] and queries[0]["tab_ex"] == ["commerce"]
