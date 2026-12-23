from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from Main.infrastructure.marketplaces.yahoo import YahooMarketplaceProvider
from Main.services.exceptions import ExternalServiceError

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "yahoo"


def _normalized_item(raw):
    return {
        "name": raw["name"],
        "price": 12000,
        "startPrice": 8000,
        "bidding": 4,
        "time": "残り30分",
        "url": "https://auctions.yahoo.co.jp/jp/auction/a123456789",
        "auctionId": "a123456789",
    }


def test_yahoo_provider_normalizes_closed_and_current_through_one_contract():
    requested_urls = []

    def fetch(url, headers):
        requested_urls.append(url)
        return SimpleNamespace(text="fixture")

    provider = YahooMarketplaceProvider(
        fetch=fetch,
        extract=lambda html: [{"name": "中古カメラ"}],
        normalize=_normalized_item,
    )

    closed = provider.search_closed("カメラ & レンズ")
    current = provider.search_current("カメラ & レンズ")

    assert len(closed) == 2
    assert len(current) == 2
    assert closed[0] == current[0]
    assert closed[0].marketplace == "yahoo_auctions_jp"
    assert closed[0].external_id == "a123456789"
    closed_query = parse_qs(urlsplit(requested_urls[0]).query)
    current_query = parse_qs(urlsplit(requested_urls[2]).query)
    # The keyword is the last path segment (closed) or the one before the category (current).
    assert unquote(urlsplit(requested_urls[0]).path).endswith("/closedsearch/カメラ & レンズ")
    assert closed_query["va"] == ["カメラ & レンズ"]
    assert unquote(urlsplit(requested_urls[2]).path).endswith("/search/カメラ & レンズ/0")
    assert "p" not in current_query


def test_yahoo_provider_fails_only_when_every_page_fetch_fails():
    provider = YahooMarketplaceProvider(
        fetch=lambda *args, **kwargs: (_ for _ in ()).throw(ExternalServiceError("private")),
        extract=lambda html: [],
        normalize=_normalized_item,
    )

    with pytest.raises(ExternalServiceError, match="外部サービス"):
        provider.search_closed("カメラ")


def test_yahoo_provider_derives_external_id_from_public_url():
    def normalize_without_id(raw):
        item = _normalized_item(raw)
        item.pop("auctionId")
        return item

    provider = YahooMarketplaceProvider(
        fetch=lambda *args, **kwargs: SimpleNamespace(text="fixture"),
        extract=lambda html: [{"name": "中古カメラ"}],
        normalize=normalize_without_id,
    )

    assert provider.search_current("カメラ")[0].external_id == "a123456789"


def test_provider_carries_category_condition_shipping_and_sale_type():
    html = (FIXTURE_DIR / "search_market_facts.html").read_text(encoding="utf-8")
    provider = YahooMarketplaceProvider(fetch=lambda url, **_: SimpleNamespace(text=html))

    items = {item.external_id: item.as_current_item("1日") for item in provider.search_current("x")}

    paid, free, unknown = (items[key] for key in ("m100000001", "m100000002", "m100000003"))
    assert (paid["categoryId"], paid["categoryName"]) == ("2084317516", "PS5本体")
    assert (paid["itemCondition"], paid["shippingFee"], paid["isFixedPrice"]) == (
        "USED40",
        1200,
        False,
    )
    assert (free["shippingFee"], free["isFixedPrice"]) == (0, True)
    assert unknown["shippingFee"] is None
    assert unknown["isFixedPrice"] is None
    assert unknown["categoryId"] == ""


def _history(total, *, fail_at=None):
    offsets = []

    def fetch(url, headers, **options):
        offset = int(parse_qs(urlsplit(url).query)["b"][0])
        # Only the first page may be retried; the rest must not delay the user.
        assert options.get("max_retries") == (None if offset == 1 else 1)
        offsets.append(offset)
        if offset == fail_at:
            raise ExternalServiceError("private")
        return SimpleNamespace(text=f'{{"totalResultsAvailable":{total},"b":{offset}}}')

    provider = YahooMarketplaceProvider(
        fetch=fetch,
        extract=lambda html: [{"name": "中古カメラ", "offset": html.rsplit(":", 1)[1][:-1]}],
        normalize=lambda raw: _normalized_item(raw) | {"auctionId": f"a{int(raw['offset']):09d}"},
    )
    return provider.search_closed_history("カメラ"), offsets


@pytest.mark.parametrize(
    ("total", "expected"),
    [
        (80, [1]),
        (250, [1, 101, 201]),
        (800, [1, 101, 201, 301, 401, 501, 601, 701]),
        (7101, [1, 1001, 2001, 3001, 4001, 5001, 6001, 7002]),
    ],
)
def test_history_pages_are_spread_over_every_result(total, expected):
    items, offsets = _history(total)
    assert offsets == pytest.approx(expected, abs=1)
    assert len(items) == len(offsets)


def test_history_stays_below_the_position_yahoo_refuses():
    _, offsets = _history(50_000)
    assert len(offsets) == 8
    assert offsets[-1] <= 14_000


def test_history_keeps_what_it_has_when_a_later_page_fails():
    items, offsets = _history(800, fail_at=201)
    assert offsets == [1, 101, 201]
    assert len(items) == 2
    with pytest.raises(ExternalServiceError):
        _history(800, fail_at=1)
