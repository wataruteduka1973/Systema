"""保存済み相場データの時系列集計。30日後の予想は market_forecast を参照。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from Main.domain.product_condition import enrich_market_items, summarize_condition_market
from Main.services.market_statistics import analyze_market_prices


def parse_auction_date(value: object, reference: datetime) -> datetime | None:
    """Yahooの日付表記とISO 8601を、比較可能な日時へ変換する。"""
    text = str(value or "").strip()
    if not text or text == "N/A":
        return None
    try:
        if len(text) >= 10 and text[4] == "-" and text[7] == "-":
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed
        parsed = datetime.strptime(f"{reference.year}/{text}", "%Y/%m/%d %H:%M")
        return parsed.replace(year=reference.year - 1) if parsed > reference else parsed
    except (TypeError, ValueError):
        return None


def analyze_stored_market(items: list[dict[str, Any]], reference: datetime) -> dict[str, Any]:
    """保存済み相場データからサマリー・日次推移・状態別統計を作る。"""
    normalized = [
        {
            "name": item.get("Name", ""),
            "price": item.get("EndPrice"),
            "date": parse_auction_date(item.get("SearchDay"), reference),
        }
        for item in items
    ]
    enriched = enrich_market_items(normalized)
    return {
        "summary": analyze_market_prices(enriched),
        "timeSeries": _daily_series(enriched),
        "conditionMarket": summarize_condition_market(enriched),
    }


def analyze_snapshot_history(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """検索実行時刻ごとの価格中央値とIQRを履歴グラフ用に集計する。"""
    rows = [
        {"snapshot": item.get("SearchDay"), "price": positive_number(item.get("EndPrice"))}
        for item in items
    ]
    frame = pd.DataFrame(rows)
    if frame.empty:
        return []
    frame["snapshot"] = pd.to_datetime(frame["snapshot"], errors="coerce")
    frame = frame.dropna(subset=["snapshot", "price"])
    if frame.empty:
        return []
    points = []
    for snapshot, group in frame.groupby("snapshot"):
        prices = group["price"].astype("float64")
        q1, q3 = float(prices.quantile(0.25)), float(prices.quantile(0.75))
        iqr = q3 - q1
        inliers = prices[(prices >= max(0.0, q1 - 1.5 * iqr)) & (prices <= q3 + 1.5 * iqr)]
        if inliers.empty:
            inliers = prices
        points.append(
            {
                "date": snapshot.isoformat(),
                "median": int(round(inliers.median())),
                "q1": int(round(inliers.quantile(0.25))),
                "q3": int(round(inliers.quantile(0.75))),
                "count": int(inliers.count()),
            }
        )
    return points


def _daily_series(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = [
        item
        for item in items
        if item.get("date") is not None and positive_number(item.get("price"))
    ]
    if not rows:
        return []
    frame = pd.DataFrame(rows)
    frame["day"] = pd.to_datetime(frame["date"]).dt.normalize()
    daily = frame.groupby("day")["price"].agg(
        median="median",
        q1=lambda values: values.quantile(0.25),
        q3=lambda values: values.quantile(0.75),
        count="count",
    )
    return [
        {
            "date": index.date().isoformat(),
            "median": int(round(row["median"])),
            "q1": int(round(row["q1"])),
            "q3": int(round(row["q3"])),
            "count": int(row["count"]),
        }
        for index, row in daily.iterrows()
    ]


def positive_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None
