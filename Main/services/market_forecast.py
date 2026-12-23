"""落札データから現在の相場と30日後の見込みを、カテゴリ・状態の条件別に求める。

The expected price is the median of the last 30 days, not a trend line. Compared on real sales
(see docs/features/market-prediction.md), extrapolating a trend made the error larger.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from Main.domain.comparable_market import item_total
from Main.domain.product_condition import CONDITION_LABELS, classify_product_condition
from Main.services.time_series_analysis import parse_auction_date, positive_number

LOOKBACK_DAYS = 180
HORIZON_DAYS = 30
LEVEL_DAYS = 30
# With few recent sales the newest ones are used instead, however old they are.
MINIMUM_LEVEL_SALES = 10
# About 80% of real 30-day changes stayed within this share of the price spread.
RANGE_SPREAD_SHARE = 0.4
SAMPLING_ERROR_FACTOR = 1.6  # 80% error of a median, in sigmas times 1/sqrt(n).
MINIMUM_RANGE = 0.05

# Yahoo splits one product into several categories (auction / flea market); accessories sit in
# others. Categories priced near the largest one are treated as the same product.
SIMILAR_PRICE_RATIO = 2.0
MINIMUM_SEGMENT_SALES = 5
MINIMUM_CATEGORY_SALES = 10
MAXIMUM_CATEGORIES = 5

BACKTEST_WINDOWS = 8
BACKTEST_STEP_DAYS = 15
# Sampled pages leave gaps, so "30 days later" accepts sales in this span.
BACKTEST_TARGET_DAYS = (20, 45)
BACKTEST_MINIMUM_SALES = 8

REGULAR = "regular"
REGULAR_LABEL = "すべて（ジャンク除く）"


@dataclass(frozen=True)
class _Sale:
    date: datetime
    price: float
    condition: str
    category: str
    category_name: str
    source_date: object


def _sales(items: Iterable[Mapping[str, Any]], reference: datetime) -> list[_Sale]:
    cutoff = reference - timedelta(days=LOOKBACK_DAYS)
    sales = []
    for item in items:
        date = parse_auction_date(item.get("time"), reference)
        if date is None or not cutoff <= date <= reference:
            continue
        if positive_number(item.get("price")) is None:
            continue
        condition = str(item.get("condition") or "")
        if condition not in CONDITION_LABELS:
            condition = classify_product_condition(item.get("name"), item.get("itemCondition"))[
                "condition"
            ]
        sales.append(
            _Sale(
                date=date,
                price=float(item_total(item)),
                condition=condition,
                category=str(item.get("categoryId") or ""),
                category_name=str(item.get("categoryName") or ""),
                source_date=item.get("time"),
            )
        )
    return sorted(sales, key=lambda sale: sale.date)


def _main_categories(sales: Sequence[_Sale]) -> set[str]:
    prices: dict[str, list[float]] = defaultdict(list)
    for sale in sales:
        prices[sale.category].append(sale.price)
    if not prices:
        return set()
    base = float(np.median(max(prices.values(), key=len)))
    return {
        category
        for category, values in prices.items()
        if 1 / SIMILAR_PRICE_RATIO <= float(np.median(values)) / base <= SIMILAR_PRICE_RATIO
    }


def _outlier_mask(prices: np.ndarray) -> np.ndarray:
    """Tukey fences on the log price, so cheap and expensive extremes are treated alike."""
    logs = np.log(prices)
    q1, q3 = np.percentile(logs, [25, 75])
    margin = 1.5 * (q3 - q1)
    mask: np.ndarray = (logs < q1 - margin) | (logs > q3 + margin)
    return mask


def _outliers(sales: Sequence[_Sale]) -> np.ndarray:
    """Judge each sale against its own 30-day stretch.

    Fences over the whole period would discard a real price move as if it were an outlier.
    """
    prices = np.array([sale.price for sale in sales])
    stretch = np.array([(sales[-1].date - sale.date).days // LEVEL_DAYS for sale in sales])
    result = np.zeros(len(sales), dtype=bool)
    for value in np.unique(stretch):
        inside = stretch == value
        result[inside] = _outlier_mask(prices[inside])
    return result


def _recent(sales: Sequence[_Sale], days: int = LEVEL_DAYS) -> list[_Sale]:
    """Sales of the last `days` before the newest one, or the newest few when that is too thin."""
    start = sales[-1].date - timedelta(days=days)
    recent = [sale for sale in sales if sale.date >= start]
    return recent if len(recent) >= MINIMUM_LEVEL_SALES else list(sales[-MINIMUM_LEVEL_SALES:])


@dataclass(frozen=True)
class _Level:
    price: float
    q1: float
    q3: float
    lower: float
    upper: float
    count: int


def _level(sales: Sequence[_Sale]) -> _Level:
    """Expected price and the range that should hold the median 30 days later about 8 in 10 times."""
    recent = np.array([sale.price for sale in _recent(sales)])
    kept = recent[~_outlier_mask(recent)]
    q1, price, q3 = (float(value) for value in np.percentile(kept, [25, 50, 75]))
    sigma = float(np.log(q3 / q1)) / 1.35
    width = max(
        sigma * (RANGE_SPREAD_SHARE**2 + SAMPLING_ERROR_FACTOR**2 / len(kept)) ** 0.5,
        MINIMUM_RANGE,
    )
    return _Level(
        price=price,
        q1=q1,
        q3=q3,
        lower=price * float(np.exp(-width)),
        upper=price * float(np.exp(width)),
        count=len(kept),
    )


def _backtest(sales: Sequence[_Sale]) -> dict[str, Any]:
    """Repeat the forecast at past dates with only the sales known then."""
    points = []
    seen: set[datetime] = set()
    newest = sales[-1].date
    for step in range(LOOKBACK_DAYS // BACKTEST_STEP_DAYS):
        candidate = newest - timedelta(days=BACKTEST_TARGET_DAYS[0] + step * BACKTEST_STEP_DAYS)
        known = [sale for sale in sales if sale.date <= candidate]
        if len(known) < MINIMUM_LEVEL_SALES:
            break
        cutoff = known[-1].date
        if cutoff in seen:
            continue
        seen.add(cutoff)
        start, end = (cutoff + timedelta(days=days) for days in BACKTEST_TARGET_DAYS)
        later = [sale.price for sale in sales if start <= sale.date <= end]
        if len(later) < BACKTEST_MINIMUM_SALES:
            continue
        level = _level(known)
        actual = float(np.median(later))
        error = abs(level.price - actual)
        points.append(
            {
                "cutoffDate": cutoff.date().isoformat(),
                "targetDate": (cutoff + timedelta(days=HORIZON_DAYS)).date().isoformat(),
                "predictedPrice": round(level.price),
                "predictedRange": [round(level.lower), round(level.upper)],
                "actualPrice": round(actual),
                "absoluteError": round(error),
                "percentageError": round(error / actual * 100, 1),
                "withinInterval": level.lower <= actual <= level.upper,
            }
        )
        if len(points) == BACKTEST_WINDOWS:
            break
    points.reverse()
    if not points:
        return {
            "available": False,
            "horizonDays": HORIZON_DAYS,
            "windowCount": 0,
            "points": [],
            "warning": "約30日の間隔をあけて比べられる落札が足りないため、検証できません。",
        }
    errors = np.array([point["absoluteError"] for point in points], dtype=float)
    return {
        "available": True,
        "horizonDays": HORIZON_DAYS,
        "windowCount": len(points),
        "mae": round(float(np.mean(errors))),
        "rmse": round(float(np.sqrt(np.mean(errors**2)))),
        "mape": round(float(np.mean([point["percentageError"] for point in points])), 1),
        "intervalCoverage": round(
            sum(bool(point["withinInterval"]) for point in points) / len(points) * 100, 1
        ),
        "points": points,
        "warning": "" if len(points) >= 3 else "検証できた時点が少ないため、参考値です。",
    }


def _change(sales: Sequence[_Sale], level: _Level) -> dict[str, Any] | None:
    """Observed move against the sales around 90 days before; never extrapolated."""
    newest = sales[-1].date
    start, end = newest - timedelta(days=120), newest - timedelta(days=60)
    earlier = np.array([sale.price for sale in sales if start <= sale.date < end])
    if len(earlier) < MINIMUM_LEVEL_SALES:
        return None
    before = float(np.median(earlier[~_outlier_mask(earlier)]))
    return {"previousMedian": round(before), "percent": round((level.price / before - 1) * 100, 1)}


def _reliability(
    level: _Level, sales: Sequence[_Sale], backtest: Mapping[str, Any]
) -> dict[str, str]:
    span = (sales[-1].date - sales[0].date).days
    if level.count < MINIMUM_LEVEL_SALES:
        return _rating("low", f"直近の落札が{level.count}件しかありません")
    if level.upper / level.lower > 2:
        return _rating("low", "価格のばらつきが大きく、条件を絞ると確かめやすくなります")
    if not backtest["available"] or backtest["windowCount"] < 3:
        return _rating("medium", f"過去{span}日分のデータで、予想の検証が十分にできません")
    if backtest["mape"] > 20:
        return _rating("low", f"過去の検証で平均{backtest['mape']}%ずれています")
    if backtest["mape"] > 10:
        return _rating("medium", f"過去の検証で平均{backtest['mape']}%ずれています")
    if backtest["intervalCoverage"] < 60:
        return _rating("medium", "過去の検証では、見込み範囲を外れることが多くありました")
    return _rating("high", f"過去の検証で平均{backtest['mape']}%のずれに収まっています")


def _rating(level: str, reason: str) -> dict[str, str]:
    return {
        "level": level,
        "label": {"high": "高め", "medium": "ふつう", "low": "低め"}[level],
        "reason": reason,
    }


def _weekly(sales: Sequence[_Sale]) -> list[dict[str, Any]]:
    weeks: dict[datetime, list[float]] = defaultdict(list)
    for sale in sales:
        day = sale.date.replace(hour=0, minute=0, second=0, microsecond=0)
        weeks[day - timedelta(days=day.weekday())].append(sale.price)
    return [_period(week, prices) for week, prices in sorted(weeks.items())]


def _period(start: datetime, prices: Sequence[float]) -> dict[str, Any]:
    q1, middle, q3 = np.percentile(prices, [25, 50, 75])
    return {
        "date": start.date().isoformat(),
        "median": round(float(middle)),
        "q1": round(float(q1)),
        "q3": round(float(q3)),
        "count": len(prices),
    }


def _segment(sales: Sequence[_Sale]) -> dict[str, Any]:
    outliers = _outliers(sales)
    clean = [sale for sale, outlier in zip(sales, outliers, strict=True) if not outlier]
    level = _level(sales)
    backtest = _backtest(sales)
    interval = [round(level.lower), round(level.upper)]
    return {
        "currentMedian": round(level.price),
        "typicalRange": [round(level.q1), round(level.q3)],
        "recentCount": level.count,
        "predicted_price": round(level.price),
        "prediction_interval": interval,
        "change": _change(sales, level),
        "reliability": _reliability(level, sales, backtest),
        "weekly_trends": _weekly(clean),
        "period": [sales[0].date.date().isoformat(), sales[-1].date.date().isoformat()],
        "quality": {
            "sampleCount": len(sales),
            "usedCount": len(clean),
            "outlierCount": int(outliers.sum()),
            "lookbackDays": LOOKBACK_DAYS,
            "method": f"直近{LEVEL_DAYS}日の中央値",
        },
        "backtest": backtest,
    }


def _daily_fields(sales: Sequence[_Sale]) -> dict[str, Any]:
    """Per-sale and per-day series of the default choice, kept for existing API clients."""
    outliers = _outliers(sales)
    frame = pd.DataFrame(
        {
            "day": [pd.Timestamp(sale.date).normalize() for sale in sales],
            "price": [sale.price for sale in sales],
        }
    )
    days = frame[~outliers].groupby("day")["price"]
    rolling = days.median().rolling("14D", min_periods=1).median()
    return {
        "moving_average": round(float(rolling.iloc[-1])),
        "daily_trends": [
            _period(day.to_pydatetime(), prices.to_list())
            | {"rollingMedian": round(float(rolling[day]))}
            for day, prices in days
        ],
        "price_trends": [
            {
                "date": sale.source_date,
                "isoDate": sale.date.isoformat(),
                "price": round(sale.price),
                "moving_avg": None if outlier else round(float(rolling[day])),
                "isOutlier": bool(outlier),
            }
            for sale, day, outlier in zip(sales, frame["day"], outliers, strict=True)
        ],
    }


def _scopes(sales: Sequence[_Sale]) -> list[tuple[str, str, set[str] | None]]:
    """(key, label, categories) choices; only one when every sale is the same product."""
    regular = [sale for sale in sales if sale.condition != "junk"] or list(sales)
    main = _main_categories(regular)
    grouped: dict[str, list[_Sale]] = defaultdict(list)
    for sale in regular:
        grouped[sale.category].append(sale)
    if len(grouped) < 2:
        return [("main", "すべて", None)]
    scopes: list[tuple[str, str, set[str] | None]] = [
        ("main", "主なカテゴリ（自動判定）", main),
        ("all", "すべてのカテゴリ", None),
    ]
    largest = sorted(grouped.items(), key=lambda pair: -len(pair[1]))[:MAXIMUM_CATEGORIES]
    largest = [pair for pair in largest if len(pair[1]) >= MINIMUM_CATEGORY_SALES]
    names = [group[0].category_name or "カテゴリ不明" for _, group in largest]
    for (category, group), name in zip(largest, names, strict=True):
        if names.count(name) > 1:  # Different categories can share a leaf name such as その他.
            name = f"{name}（{len(group)}件）"
        scopes.append((f"category:{category}", name, {category}))
    return scopes


def forecast_market(
    items: Iterable[Mapping[str, Any]], reference: datetime
) -> dict[str, Any] | None:
    """Analyse every useful category and condition choice; None without any dated price.

    The first choice (main categories, junk excluded) is also returned at the top level.
    """
    sales = _sales(items, reference)
    if not sales:
        return None
    segments: list[dict[str, Any]] = []
    default_sales = sales
    scopes = _scopes(sales)
    for scope, scope_label, categories in scopes:
        in_scope = [sale for sale in sales if categories is None or sale.category in categories]
        for condition, condition_label in ((REGULAR, REGULAR_LABEL), *CONDITION_LABELS.items()):
            chosen = [
                sale
                for sale in in_scope
                if (
                    sale.condition != "junk"
                    if condition == REGULAR
                    else sale.condition == condition
                )
            ]
            if len(chosen) < MINIMUM_SEGMENT_SALES:
                continue
            if not segments:
                default_sales = chosen
            segments.append(
                {
                    "scope": scope,
                    "scopeLabel": scope_label,
                    "condition": condition,
                    "conditionLabel": condition_label,
                    **_segment(chosen),
                }
            )
    if not segments:  # Too few sales to split: describe what there is.
        everything = {"scope": "main", "scopeLabel": "すべて"}
        everything |= {"condition": "all", "conditionLabel": "すべて"}
        segments.append(everything | _segment(sales))
    default = segments[0]
    return {
        **default,
        "confidence_interval": default["prediction_interval"],
        **_daily_fields(default_sales),
        "segments": segments,
    }
