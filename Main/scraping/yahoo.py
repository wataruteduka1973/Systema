import json
import re
from collections.abc import Mapping
from typing import Any

from bs4 import BeautifulSoup
from bs4.element import Tag

from Main.domain.listing_image import safe_image_url
from Main.services.exceptions import SearchParseError


class YahooAuctionParser:
    @staticmethod
    def _is_valid_auction_id(value: object) -> bool:
        return re.fullmatch(r"[a-z]?\d{8,}", str(value or ""), re.I) is not None

    @staticmethod
    def _safe_int(value: object) -> int:
        if value is None:
            return 0
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str):
            digits = re.sub(r"[^\d]", "", value)
            return int(digits) if digits else 0
        return 0

    @staticmethod
    def _normalize_time_value(value: object) -> str:
        if value is None or value == "N/A":
            return "N/A"

        text = str(value).strip()
        if not text:
            return "N/A"
        if re.match(r"^\d{4}-\d{2}-\d{2}[T\s]", text):
            return text

        tokens = re.findall(r"(\d+)\s*(日|時間|分|秒)", text)
        if not tokens:
            return text

        return "".join(f"{amount}{unit}" for amount, unit in tokens)

    @staticmethod
    def _is_valid_title_text(text: str) -> bool:
        if not text:
            return False

        cleaned = re.sub(r"\s+", " ", text).strip()
        if not cleaned or len(cleaned) < 2:
            return False
        if re.fullmatch(
            r"(?i)(?:商品リンクURL|商品リンク|help|ヘルプ|ログイン|マイページ|検索|トップ|カテゴリ|お問い合わせ|規約|プライバシー|検索条件)",
            cleaned,
        ):
            return False
        if re.fullmatch(r"(?i)(?:itemid|auctionid|id)[\s:：]*[a-z0-9]+", cleaned):
            return False
        if re.fullmatch(r"(?i)z\d+", cleaned):
            return False
        if re.fullmatch(r"[\d\s\-_/,]+", cleaned):
            return False
        # Exclude UI component names (Item prefix, camelCase patterns, common UI keywords)
        if cleaned.startswith("Item "):
            return False
        if re.search(
            r"(?:Filter|Expand|Sort|Mode|Link|Controls|Conditions|Select|__next|wrapper|acls)",
            cleaned,
            re.IGNORECASE,
        ):
            return False
        # Exclude pure camelCase identifiers without proper nouns (likely internal class/ID names)
        if re.fullmatch(r"[a-z][a-zA-Z0-9]*$", cleaned) and len(cleaned) < 5:
            return False
        return True

    @staticmethod
    def _pick_title_tag(card: Tag) -> Tag | None:
        selectors = [
            ".Product__titleLink.js-browseHistory-add.js-rapid-override",
            ".Product__titleLink.js-browseHistory-add",
            ".Product__titleLink",
        ]
        for selector in selectors:
            tag = card.select_one(selector)
            if tag and tag.get("title"):
                return tag
            if tag and YahooAuctionParser._is_valid_title_text(tag.get_text(" ", strip=True)):
                return tag

        # Fallback for generic product card markup that does not use Product__titleLink
        fallback = card.select_one(
            'a[href*="/jp/auction/"], a[href*="/item/"], a[href*="yahoo.co.jp/jp/auction/"], a[href*="paypayfleamarket.yahoo.co.jp/item/"], h3, h4, span.title, .title, .item-name'
        )
        if fallback and YahooAuctionParser._is_valid_title_text(fallback.get_text(" ", strip=True)):
            return fallback
        return None

    @staticmethod
    def _card_image_url(card: Tag) -> str:
        """First allowed image in a result card; lazy-loading attributes win over src."""
        for image in card.select(".Product__imageData, img"):
            for attribute in ("data-src", "data-original", "src"):
                url = safe_image_url(image.get(attribute))
                if url:
                    return url
        return ""

    @staticmethod
    def _find_item_list(node: object) -> list[dict[str, Any]] | None:
        if isinstance(node, list):
            for item in node:
                result = YahooAuctionParser._find_item_list(item)
                if result is not None:
                    return result
            return None

        if isinstance(node, dict):
            if "items" in node and isinstance(node["items"], list):
                candidate_items = node["items"]
                if candidate_items and all(isinstance(item, dict) for item in candidate_items[:3]):
                    if any("title" in item or "name" in item for item in candidate_items[:3]):
                        return candidate_items
            for value in node.values():
                result = YahooAuctionParser._find_item_list(value)
                if result is not None:
                    return result

        return None

    @staticmethod
    def extract_total_results(html: str) -> int | None:
        """How many results the whole search has, or None when the page does not say."""
        match = re.search(r'"totalResultsAvailable"\s*:\s*(\d+)', html or "")
        return int(match.group(1)) if match else None

    @classmethod
    def extract_listing_items(cls, html: str) -> list[dict[str, Any]]:
        if not html:
            return []

        malformed_payload = False

        match = re.search(
            r'<script[^>]*id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>', html, re.S | re.I
        )
        if match:
            try:
                payload = json.loads(match.group(1))
                items = cls._find_item_list(payload)
                if items:
                    return items
            except (TypeError, ValueError, json.JSONDecodeError):
                malformed_payload = True

        soup = BeautifulSoup(html, "html.parser")
        extracted = []
        seen_ids = set()

        # Match product containers only.  ``[class*="Product"]`` also matches
        # nested elements such as Product__badge and Product__titleLink, which
        # can turn promotional labels into duplicate, zero-price listings.
        product_cards = soup.select(".Product, [data-auction-id], [data-item-id]")
        if product_cards:
            for card in product_cards:
                if card.name in {"nav", "header", "footer", "aside", "script", "style"}:
                    continue
                if card.find_parent(["nav", "header", "footer", "aside"]):
                    continue

                title_tag = YahooAuctionParser._pick_title_tag(card)
                if not title_tag:
                    continue

                title_text = title_tag.get_text(" ", strip=True)
                if not YahooAuctionParser._is_valid_title_text(title_text):
                    continue

                href = str(title_tag.get("href") or "")
                auction_id = (
                    card.get("data-auction-id")
                    or card.get("data-item-id")
                    or card.get("id")
                    or re.search(r"z\d+", href or "")
                )
                if isinstance(auction_id, re.Match):
                    auction_id = auction_id.group(0)
                auction_id = str(auction_id) if auction_id else None

                href_id = re.search(r"/(?:auction|item)/([a-z]?\d{8,})(?:[/?#]|$)", href, re.I)
                if not cls._is_valid_auction_id(auction_id) and href_id:
                    auction_id = href_id.group(1)
                if not cls._is_valid_auction_id(auction_id):
                    continue

                if re.search(
                    r"^(yahoo!\s*japan|help|ヘルプ|ログイン|マイページ|検索|トップ|カテゴリ|お問い合わせ|規約|プライバシー)$",
                    title_text,
                    re.I,
                ):
                    continue

                price_tag = card.select_one(
                    '.Product__priceValue:not(.Product__priceValue--start), .Product__priceValue, .price, [class*="Product__priceValue"]'
                )
                price_text = price_tag.get_text(" ", strip=True) if price_tag else ""
                if not price_text:
                    price_node = card.find(string=re.compile(r"(?:[￥¥]\s*)?[\d,]+\s*円"))
                    price_text = str(price_node).strip() if price_node else ""
                price = cls._safe_int(price_text)
                if price <= 0:
                    continue

                bid_tag = card.select_one(
                    '.Product__bid, dd[class*="Product__bid"], [class*="Product__bid"]'
                )
                bid_text = bid_tag.get_text(" ", strip=True) if bid_tag else ""

                time_tag = card.select_one('.Product__time, [class*="Product__time"]')
                time_text = time_tag.get_text(" ", strip=True) if time_tag else "N/A"

                flea_match = re.search(r"z\d+", href)
                key = str(auction_id or (flea_match.group(0) if flea_match else None) or title_text)
                if key in seen_ids:
                    continue
                seen_ids.add(key)

                data = {
                    "title": title_text,
                    "price": price,
                    "bidding": cls._safe_int(bid_text),
                    "time": cls._normalize_time_value(time_text),
                    "auctionId": auction_id,
                    "imageUrl": cls._card_image_url(card),
                    "url": cls.build_item_url(
                        href,
                        auction_id,
                        {
                            "isFleamarketItem": "paypayfleamarket.yahoo.co.jp" in href
                            or "item/" in href
                        },
                    ),
                }
                if not data["url"] or data["url"] == "#":
                    data["url"] = cls.build_item_url(
                        href or "",
                        auction_id,
                        {
                            "isFleamarketItem": "paypayfleamarket.yahoo.co.jp" in href
                            or "item/" in href
                        },
                    )
                extracted.append(data)
            if not extracted and malformed_payload:
                raise SearchParseError("検索ページの構造化データを解析できませんでした")
            return extracted

        for card in soup.select("article, li, div, tr"):
            if card.name in {"nav", "header", "footer", "aside", "script", "style"}:
                continue
            if card.find_parent(["nav", "header", "footer", "aside"]):
                continue

            auction_id = card.get("data-auction-id") or card.get("data-item-id") or card.get("id")
            title_tag = card.select_one(
                'a[href*="/jp/auction/"], a[href*="/item/"], a[href*="yahoo.co.jp/jp/auction/"], a[href*="paypayfleamarket.yahoo.co.jp/item/"], h3, h4, span.title, .title, .item-name'
            )
            href = str(title_tag.get("href") or "") if title_tag else ""
            if not (title_tag or auction_id or href):
                continue

            title_text = title_tag.get_text(" ", strip=True) if title_tag else ""
            if not title_text and auction_id:
                title_text = f"Item {auction_id}"

            if not title_text or len(title_text) < 2:
                continue

            if re.search(
                r"^(yahoo!\s*japan|help|ヘルプ|ログイン|マイページ|検索|トップ|カテゴリ|お問い合わせ|規約|プライバシー)$",
                title_text,
                re.I,
            ):
                continue

            auction_match = re.search(
                r"(?:/(?:auction|item)/)?([a-z]?\d{8,})(?:[/?#]|$)",
                href or str(auction_id or ""),
                re.I,
            )
            normalized_id: str | None = (
                str(auction_id)
                if cls._is_valid_auction_id(auction_id)
                else (auction_match.group(1) if auction_match else None)
            )
            if not cls._is_valid_auction_id(normalized_id):
                continue

            fallback_price_text: str | None = None
            for candidate in card.select("span, strong, div, p"):
                text = candidate.get_text(" ", strip=True)
                if re.search(r"\d", text) and len(text) <= 40:
                    fallback_price_text = text
                    break
            price = cls._safe_int(fallback_price_text) if fallback_price_text else 0
            if price <= 0:
                continue

            key = str(normalized_id)
            if key in seen_ids:
                continue
            seen_ids.add(key)

            data = {
                "title": title_text,
                "price": price,
                "auctionId": normalized_id,
            }
            if href:
                data["url"] = href
            extracted.append(data)

        if not extracted and malformed_payload:
            raise SearchParseError("検索ページの構造化データを解析できませんでした")
        return extracted

    @staticmethod
    def build_item_url(
        raw_url: object,
        auction_id: object = None,
        item: Mapping[str, Any] | None = None,
    ) -> str:
        if raw_url:
            value = str(raw_url).strip()
            if value.startswith("http://") or value.startswith("https://"):
                return value
            if value.startswith("//"):
                return "https:" + value
            if value.startswith("/item/") or value.startswith("item/") or value.startswith("z"):
                if value.startswith("z"):
                    return (
                        f"https://paypayfleamarket.yahoo.co.jp/item/{value}"
                        if auction_id is None or value.startswith(str(auction_id))
                        else f"https://paypayfleamarket.yahoo.co.jp/item/{auction_id}"
                    )
                return (
                    f"https://paypayfleamarket.yahoo.co.jp/{value}"
                    if value.startswith("item/")
                    else f"https://paypayfleamarket.yahoo.co.jp/item/{value.lstrip('/')}"
                )
            if "paypayfleamarket.yahoo.co.jp" in value:
                return value if value.startswith("http") else f'https://{value.lstrip("/")}'
            if value.startswith("/"):
                return "https://auctions.yahoo.co.jp" + value
            if value.startswith("jp/auction/") or value.startswith("auction/"):
                return "https://auctions.yahoo.co.jp/" + value
            return value
        if not auction_id:
            return "#"

        is_flea = bool(item and item.get("isFleamarketItem") is True)
        if is_flea:
            return f"https://paypayfleamarket.yahoo.co.jp/item/{auction_id}"

        return f"https://auctions.yahoo.co.jp/jp/auction/{auction_id}"

    @classmethod
    def normalize_item(cls, item: object) -> dict[str, Any]:
        if not isinstance(item, dict):
            return {}

        auction_id = item.get("auctionId") or item.get("itemId") or item.get("id")
        raw_url = (
            item.get("url")
            or item.get("auctionUrl")
            or item.get("itemUrl")
            or item.get("link")
            or item.get("itemPath")
            or item.get("auctionUrlPath")
        )
        normalized_url = cls.build_item_url(raw_url, auction_id, item)

        title = item.get("title") or item.get("name") or item.get("itemName") or "N/A"
        price = cls._safe_int(
            item.get("currentPrice")
            or item.get("price")
            or item.get("current_price")
            or item.get("priceValue")
        )
        start_price = cls._safe_int(
            item.get("startPrice")
            or item.get("initPriceNoTax")
            or item.get("startingPrice")
            or item.get("initialPrice")
            or item.get("price")
        )
        bidding = cls._safe_int(
            item.get("bidCount")
            or item.get("bidding")
            or item.get("bidderCount")
            or item.get("bidNum")
        )
        time_value = (
            item.get("endTime")
            or item.get("remainingTime")
            or item.get("time")
            or item.get("endAt")
            or "N/A"
        )

        image_url = ""
        for key in ("imageUrl", "image", "thumbnail", "thumbnailUrl", "img", "imageSrc"):
            image_url = safe_image_url(item.get(key))
            if image_url:
                break

        return {
            "title": title,
            "name": title,
            "price": price,
            "startPrice": start_price,
            "bidding": bidding,
            "time": cls._normalize_time_value(time_value),
            "url": normalized_url,
            "auctionId": auction_id,
            "imageUrl": image_url,
            **cls._market_facts(item),
        }

    @staticmethod
    def _market_facts(item: dict[str, Any]) -> dict[str, Any]:
        """Category, condition, shipping and sale type; unknown values stay "" or None."""
        category = item.get("category")
        if not isinstance(category, dict):
            category = {}
        shipping_fee = None
        for key in ("currentPriceShippingFee", "buyNowPriceShippingFee"):
            value = item.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                shipping_fee = value
                break
        if shipping_fee is None and item.get("isFreeShipping") is True:
            shipping_fee = 0
        is_fixed_price = item.get("isFixedPrice")
        return {
            "categoryId": str(category.get("id") or ""),
            "categoryName": str(category.get("name") or ""),
            "itemCondition": str(item.get("itemCondition") or ""),
            "shippingFee": shipping_fee,
            "isFixedPrice": is_fixed_price if isinstance(is_fixed_price, bool) else None,
        }
