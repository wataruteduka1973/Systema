"""出品中の商品と条件がそろう落札だけを選び、比較用の相場を求める。DB・外部I/Oは行わない。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from statistics import median
from typing import Any

# Fewer sales than this cannot support a buy decision (see evaluate_buying_opportunity).
MINIMUM_SALES = 5


@dataclass(frozen=True)
class ComparableMarket:
    median: int
    count: int
    basis: str
    label: str

    def as_evidence(self) -> dict[str, Any]:
        return {"basis": self.basis, "label": self.label, "count": self.count}


def item_total(item: Mapping[str, Any]) -> int:
    """価格＋判明している送料。送料不明の場合は価格だけを返す。"""
    price = item.get("price") or item.get("currentPrice") or 0
    fee = item.get("shippingFee")
    return int(price) + (fee if isinstance(fee, int) and not isinstance(fee, bool) else 0)


def comparable_market(
    item: Mapping[str, Any], closed_items: Sequence[Mapping[str, Any]]
) -> ComparableMarket:
    """状態分類済みの落札から比較対象を選ぶ。

    カテゴリが分かる商品は同じカテゴリの落札だけと比べ、足りなくても検索全体へは広げない
    （本体とソフトのような別の商品が混ざるため）。同じ状態の落札が足りなければ状態は混在させる。
    ジャンクの落札は常に除く。
    """
    sales = [
        sale for sale in closed_items if sale.get("condition") != "junk" and item_total(sale) > 0
    ]
    category = str(item.get("categoryId") or "")
    in_category = bool(category) and any(sale.get("categoryId") for sale in sales)
    if in_category:
        sales = [sale for sale in sales if str(sale.get("categoryId") or "") == category]

    scope = "同じカテゴリ" if in_category else "検索結果全体"
    basis = "category" if in_category else "all"
    condition = item.get("condition")
    if condition in {"new", "used"}:
        same_condition = [sale for sale in sales if sale.get("condition") == condition]
        if len(same_condition) >= MINIMUM_SALES:
            return _market(same_condition, f"{basis}_condition", f"{scope}・同じ状態")
    return _market(sales, basis, f"{scope}・状態混在")


def _market(sales: Sequence[Mapping[str, Any]], basis: str, label: str) -> ComparableMarket:
    value = round(median(item_total(sale) for sale in sales)) if sales else 0
    return ComparableMarket(median=value, count=len(sales), basis=basis, label=label)
