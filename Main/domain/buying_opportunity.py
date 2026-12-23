"""相場価格と商品状態から買い時を判定する。"""

from __future__ import annotations

import math
from typing import Any

from Main.domain.comparable_market import MINIMUM_SALES

UNDECIDED = "undecided"
ENDING_SOON_SECONDS = 3600
# An auction price is not a purchase price yet: beyond a day it is never judged, and until the
# last hour a price below half the market is treated as "bidding has not formed a price".
PRICE_FORMING_SECONDS = 86400
PRICE_FORMING_RATIO = 0.5


def evaluate_buying_opportunity(
    current_price: object,
    market_median: object,
    condition: str = "unknown",
    remaining_seconds: object = None,
    *,
    is_fixed_price: object = None,
    sales_count: object = None,
) -> dict[str, Any]:
    """価格比率を中心に、説明可能な買い時判定を返す。

    `current_price`は判明している送料を含む支払額。`is_fixed_price`がTrueでない出品は
    オークションとして扱う。`sales_count`は相場の根拠となる落札件数で、不明ならNone。
    """
    price = _positive_number(current_price)
    median_price = _positive_number(market_median)

    if condition == "junk":
        return _decision("caution", "要注意", 0, "ジャンク・故障品として出品されています")
    if price is not None and median_price is None and sales_count == 0:
        return _decision(
            "insufficient", "判定材料不足", 0, "条件の合う落札がなく、相場と比較できません"
        )
    if price is None or median_price is None:
        return _decision(
            "insufficient", "判定材料不足", 0, "有効な現在価格または相場中央値がありません"
        )

    ratio = price / median_price
    discount_rate = round((1 - ratio) * 100, 1)
    seconds = _positive_number(remaining_seconds)
    if is_fixed_price is not True and _price_is_forming(ratio, seconds):
        return _decision(
            UNDECIDED,
            "価格未確定",
            # Below "consider" and above "wait": still worth listing, never a buy signal.
            55,
            "入札で価格が上がる途中のため、まだ買い時を判定できません",
            ratio,
            discount_rate,
        )
    if ratio <= 0.70:
        status, label, base_score = "strong_buy", "かなり買い時", 90
    elif ratio <= 0.85:
        status, label, base_score = "buy", "買い時", 75
    elif ratio <= 1.00:
        status, label, base_score = "consider", "検討候補", 60
    else:
        status, label, base_score = "wait", "様子見", max(10, round(50 / ratio))

    may_rise = (
        is_fixed_price is not True
        and seconds is not None
        and ENDING_SOON_SECONDS < seconds < math.inf
        and ratio <= 1
    )
    if may_rise and status == "strong_buy":
        status, label, base_score = "buy", "買い時", 75
    few_sales = isinstance(sales_count, int) and sales_count < MINIMUM_SALES
    if few_sales and status in {"strong_buy", "buy"}:
        status, label, base_score = "consider", "検討候補", 60

    ending_soon = seconds is not None and seconds <= ENDING_SOON_SECONDS
    score = min(100, base_score + (5 if ending_soon and ratio <= 1 else 0))
    comparison = (
        f"相場中央値より{abs(discount_rate):.1f}%安い"
        if discount_rate >= 0
        else f"相場中央値より{abs(discount_rate):.1f}%高い"
    )
    reason = f"{comparison}価格です"
    if ending_soon:
        reason += "。終了まで1時間以内です"
    if may_rise:
        reason += "。終了までに入札で上がる可能性があります"
    if few_sales:
        reason += f"。比較できる落札が{sales_count}件と少ないため参考値です"

    return _decision(status, label, score, reason, ratio, discount_rate, ending_soon)


def _price_is_forming(ratio: float, seconds: float | None) -> bool:
    # A price above the market can only rise, so "wait" is already certain.
    if seconds is None or ratio > 1 or not math.isfinite(seconds):
        return False
    if seconds > PRICE_FORMING_SECONDS:
        return True
    return seconds > ENDING_SOON_SECONDS and ratio < PRICE_FORMING_RATIO


def _positive_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return float(value)


def _decision(
    status: str,
    label: str,
    score: int,
    reason: str,
    price_ratio: float | None = None,
    discount_rate: float | None = None,
    ending_soon: bool = False,
) -> dict[str, Any]:
    return {
        "status": status,
        "label": label,
        "score": score,
        "reason": reason,
        "priceRatio": round(price_ratio, 3) if price_ratio is not None else None,
        "discountRate": discount_rate,
        "endingSoon": ending_soon,
    }
