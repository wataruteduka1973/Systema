"""Yahoo!オークションの検索取得アダプター。"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping
from math import ceil
from time import monotonic
from typing import Any, Protocol
from urllib.parse import quote, urlencode

from Main.domain.auction_time import format_remaining_time
from Main.domain.listing_image import safe_image_url
from Main.domain.market_listing import MarketListingObservation, market_facts
from Main.infrastructure.http import get_with_retry
from Main.scraping.yahoo import YahooAuctionParser
from Main.services.exceptions import ExternalServiceError, SearchParseError
from Main.services.external_search import normalize_search_keyword
from Main.services.marketplace import MarketplaceProvider

logger = logging.getLogger("search_logger")
EXTERNAL_SERVICE_MESSAGE = "外部サービスからデータを取得できませんでした"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}


class Response(Protocol):
    @property
    def text(self) -> str: ...


Fetch = Callable[..., Response]
Extract = Callable[[str], list[dict[str, Any]]]
Normalize = Callable[[object], dict[str, Any]]


CLOSED_SEARCH_URL = "https://auctions.yahoo.co.jp/closedsearch/closedsearch/{keyword}"
# The trailing segment is the category; 0 searches every category.
CURRENT_SEARCH_URL = "https://auctions.yahoo.co.jp/search/search/{keyword}/0"


PAGE_SIZE = 100
HISTORY_PAGES = 8
# Yahoo answers with an error for positions somewhat above this (checked 2026-12).
HISTORY_MAX_POSITION = 14_000
# Stay well inside the web server's 30-second request limit.
HISTORY_TIME_BUDGET_SECONDS = 15.0
HISTORY_PAGE_TIMEOUT = 8


def _build_url(base_url: str, keyword: str, parameters: Mapping[str, object]) -> str:
    """Yahoo puts the keyword in the path (since 2026-12); the old ?p= form now answers 301,
    which the fetcher refuses. Every character, "/" included, is percent-encoded."""
    return f"{base_url.format(keyword=quote(keyword, safe=''))}?{urlencode(parameters)}"


def _listing_external_id(item: Mapping[str, Any]) -> str:
    external_id = str(item.get("auctionId") or "").strip()
    if external_id:
        return external_id
    match = re.search(
        r"/(?:auction|item)/([a-z]?\d{8,})(?:[/?#]|$)", str(item.get("url") or ""), re.I
    )
    return match.group(1) if match else ""


def _is_valid_listing(item: Mapping[str, Any]) -> bool:
    title = str(item.get("name") or "").strip()
    price = item.get("price")
    external_id = _listing_external_id(item)
    return (
        YahooAuctionParser._is_valid_title_text(title)
        and isinstance(price, (int, float))
        and not isinstance(price, bool)
        and price > 0
        and re.fullmatch(r"[a-z]?\d{8,}", external_id, re.I) is not None
    )


def _history_offsets(total: int | None) -> list[int]:
    """Start positions of the pages after the first, evenly spread over the reachable results."""
    if total is None:
        return [PAGE_SIZE + 1]
    reachable = min(total, HISTORY_MAX_POSITION)
    pages = min(HISTORY_PAGES, ceil(reachable / PAGE_SIZE))
    if pages < 2:
        return []
    if reachable <= HISTORY_PAGES * PAGE_SIZE:
        return [page * PAGE_SIZE + 1 for page in range(1, pages)]
    last = reachable - PAGE_SIZE + 1
    return [1 + round((last - 1) * page / (pages - 1)) for page in range(1, pages)]


class YahooMarketplaceProvider:
    marketplace = "yahoo_auctions_jp"

    def __init__(
        self,
        *,
        fetch: Fetch = get_with_retry,
        extract: Extract = YahooAuctionParser.extract_listing_items,
        normalize: Normalize = YahooAuctionParser.normalize_item,
    ) -> None:
        self._fetch = fetch
        self._extract = extract
        self._normalize = normalize

    def search_closed(self, keyword: str) -> list[MarketListingObservation]:
        normalized_keyword = normalize_search_keyword(keyword)
        urls = [
            _build_url(
                CLOSED_SEARCH_URL,
                normalized_keyword,
                {
                    "va": normalized_keyword,
                    "b": offset,
                    "n": 100,
                    "select": 6,
                },
            )
            for offset in (1, 101)
        ]
        return self._search_pages(urls, current=False)

    def search_closed_history(self, keyword: str) -> list[MarketListingObservation]:
        """Closed sales sampled across the whole period Yahoo keeps (about 180 days).

        Results are ordered by end date, so the two newest pages of a popular keyword cover only
        a few days. This reads the newest page, then up to HISTORY_PAGES - 1 pages spread evenly
        over the rest. Only the first page must succeed; the others are not retried.
        """
        normalized_keyword = normalize_search_keyword(keyword)
        started = monotonic()

        def fetch_page(offset: int, **options: int) -> str:
            query = {"va": normalized_keyword, "b": offset, "n": PAGE_SIZE, "select": 6}
            url = _build_url(CLOSED_SEARCH_URL, normalized_keyword, query)
            return self._fetch(url, headers=HEADERS, **options).text

        first = fetch_page(1)
        observations = {item.external_id: item for item in self._observations(first)}
        total = YahooAuctionParser.extract_total_results(first)
        for offset in _history_offsets(total):
            if monotonic() - started > HISTORY_TIME_BUDGET_SECONDS:
                logger.warning("Yahoo history sampling stopped at its time budget")
                break
            try:
                page = self._observations(
                    fetch_page(offset, max_retries=1, timeout=HISTORY_PAGE_TIMEOUT)
                )
            except (ExternalServiceError, SearchParseError):
                logger.warning("Yahoo history page skipped offset=%s", offset)
                break  # Do not keep asking a site that has started to refuse.
            for item in page:
                observations.setdefault(item.external_id, item)
        return list(observations.values())

    def search_current(self, keyword: str) -> list[MarketListingObservation]:
        normalized_keyword = normalize_search_keyword(keyword)
        urls = [
            _build_url(
                CURRENT_SEARCH_URL,
                normalized_keyword,
                {
                    "tab_ex": "commerce",
                    "aq": "-",
                    "f": "0:1",
                    "b": offset,
                    "n": 100,
                },
            )
            for offset in (1, 101)
        ]
        return self._search_pages(urls, current=True)

    def _observations(self, html: str) -> list[MarketListingObservation]:
        observations = []
        for raw_item in self._extract(html):
            item = self._normalize(raw_item)
            if not _is_valid_listing(item):
                continue
            observations.append(
                MarketListingObservation(
                    marketplace=self.marketplace,
                    external_id=_listing_external_id(item),
                    name=str(item["name"]),
                    price=int(item["price"]),
                    start_price=int(item["startPrice"]),
                    bidding=int(item["bidding"]),
                    time=str(item["time"]),
                    url=str(item["url"]),
                    image_url=safe_image_url(item.get("imageUrl")),
                    **market_facts(item),
                )
            )
        return observations

    def _search_pages(self, urls: list[str], *, current: bool) -> list[MarketListingObservation]:
        observations: list[MarketListingObservation] = []
        successful_pages = 0
        for url in urls:
            try:
                response = self._fetch(url, headers=HEADERS)
                successful_pages += 1
                page = self._observations(response.text)
                if not page and not current:
                    logger.warning("No Yahoo item data extracted")
                observations.extend(page)
            except SearchParseError:
                raise
            except ExternalServiceError:
                logger.exception("Yahoo検索ページの取得に失敗しました")
                continue
            except Exception:
                logger.exception("Yahoo検索ページの解析に失敗しました")
                raise SearchParseError("検索ページを解析できませんでした") from None
        if successful_pages == 0:
            raise ExternalServiceError(EXTERNAL_SERVICE_MESSAGE)
        return observations[:200]


def closed_items(provider: MarketplaceProvider, keyword: str) -> list[dict[str, object]]:
    return [item.as_closed_item() for item in provider.search_closed(keyword)]


def current_items(provider: MarketplaceProvider, keyword: str) -> list[dict[str, object]]:
    return [
        item.as_current_item(format_remaining_time(item.time))
        for item in provider.search_current(keyword)
    ]
