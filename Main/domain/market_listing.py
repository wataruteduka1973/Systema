"""市場に依存しない最小の商品観測値。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class MarketListingObservation:
    marketplace: str
    external_id: str
    name: str
    price: int
    start_price: int
    bidding: int
    time: str
    url: str
    image_url: str = ""
    # Optional facts used to judge the price; "" / None mean the source did not say.
    category_id: str = ""
    category_name: str = ""
    item_condition: str = ""
    shipping_fee: int | None = None  # 0 is free shipping, None is unknown.
    is_fixed_price: bool | None = None

    def _market_facts(self) -> dict[str, object]:
        return {
            "categoryId": self.category_id,
            "categoryName": self.category_name,
            "itemCondition": self.item_condition,
            "shippingFee": self.shipping_fee,
            "isFixedPrice": self.is_fixed_price,
        }

    def as_closed_item(self) -> dict[str, object]:
        return {
            "name": self.name,
            "price": self.price,
            "startPrice": self.start_price,
            "bidding": self.bidding,
            "time": self.time,
            "url": self.url,
            **self._market_facts(),
        }

    def as_current_item(self, remaining_time: str) -> dict[str, object]:
        return {
            "name": self.name,
            "currentPrice": self.price,
            "bidding": self.bidding,
            "remainingTime": remaining_time,
            "url": self.url,
            "imageUrl": self.image_url,
            **self._market_facts(),
        }


def market_facts(item: Mapping[str, Any]) -> dict[str, Any]:
    """Read the optional observation fields back from a normalized or legacy item dict."""
    fee = item.get("shippingFee")
    fixed = item.get("isFixedPrice")
    return {
        "category_id": str(item.get("categoryId") or ""),
        "category_name": str(item.get("categoryName") or ""),
        "item_condition": str(item.get("itemCondition") or ""),
        "shipping_fee": (
            fee if isinstance(fee, int) and not isinstance(fee, bool) and fee >= 0 else None
        ),
        "is_fixed_price": fixed if isinstance(fixed, bool) else None,
    }
