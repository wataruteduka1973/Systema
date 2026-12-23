"""Current level, category separation, range and backtest of the market forecast."""

from datetime import datetime, timedelta

import pytest

from Main.services.market_forecast import forecast_market

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 23, 18)
EVERY_DAY = range(0, 180)


def _sale(days_ago, price, *, category="1", name="中古 本体", **values):
    return {
        "name": name,
        "time": (NOW - timedelta(days=days_ago)).isoformat(),
        "price": price,
        "categoryId": category,
        "categoryName": f"カテゴリ{category}",
        **values,
    }


def _steady(price, *, days=EVERY_DAY, **values):
    """Prices around `price` with a fixed 10% spread."""
    return [_sale(day, round(price * (0.95 + day % 5 * 0.025)), **values) for day in days]


def _segment(result, scope, condition):
    return next(
        item
        for item in result["segments"]
        if (item["scope"], item["condition"]) == (scope, condition)
    )


def test_a_few_rising_days_are_not_extrapolated():
    # What the newest pages of a popular keyword look like: five days with a rising price.
    items = [_sale(day / 10, 24000 - day * 80) for day in range(50)]

    result = forecast_market(items, NOW)

    assert result["predicted_price"] == result["currentMedian"] == pytest.approx(22040, abs=50)
    low, high = result["prediction_interval"]
    assert low < result["predicted_price"] < high < 24500
    assert result["change"] is None
    assert result["backtest"]["available"] is False
    assert result["reliability"]["level"] == "medium"


def test_the_level_uses_the_last_30_days_and_reports_the_past_move():
    items = _steady(8000, days=range(0, 31)) + _steady(10000, days=range(31, 180))

    result = forecast_market(items, NOW)

    assert result["currentMedian"] == 8000
    assert result["change"] == {"previousMedian": 10000, "percent": -20.0}


def test_accessories_are_separated_and_similar_categories_are_merged():
    items = (
        _steady(10000)
        + _steady(13000, days=range(0, 180, 3), category="2")
        + _steady(800, days=range(0, 180, 2), category="3")
    )

    result = forecast_market(items, NOW)

    assert result["scope"] == "main"
    assert result["quality"]["sampleCount"] == 180 + 60
    assert _segment(result, "category:3", "regular")["currentMedian"] == 800
    assert _segment(result, "all", "regular")["quality"]["sampleCount"] == 180 + 60 + 90
    assert _segment(result, "category:2", "used")["scopeLabel"] == "カテゴリ2"


def test_junk_is_excluded_by_default_and_selectable():
    items = _steady(10000) + _steady(2000, name="ジャンク 本体", days=range(0, 180, 2))

    result = forecast_market(items, NOW)

    assert result["condition"] == "regular"
    assert result["currentMedian"] == 10000
    assert _segment(result, "main", "junk")["currentMedian"] == 2000


def test_known_shipping_is_added_to_the_price():
    result = forecast_market(_steady(1000, shippingFee=500), NOW)
    assert result["currentMedian"] == 1500


def test_categories_with_the_same_name_are_told_apart():
    items = _steady(10000, categoryName="その他") + _steady(
        500, category="2", categoryName="その他", days=range(0, 180, 2)
    )
    labels = {item["scope"]: item["scopeLabel"] for item in forecast_market(items, NOW)["segments"]}
    assert labels["category:1"] == "その他（180件）"
    assert labels["category:2"] == "その他（90件）"


def test_backtest_only_uses_sales_known_at_each_date():
    # The price doubles 60 days ago; forecasts made before that cannot know it.
    items = _steady(20000, days=range(0, 60)) + _steady(10000, days=range(60, 180))

    backtest = forecast_market(items, NOW)["backtest"]

    assert backtest["windowCount"] >= 5
    before = [point for point in backtest["points"] if point["cutoffDate"] < "2026-10-20"]
    assert before and all(point["predictedPrice"] == 10000 for point in before)
    assert any(point["actualPrice"] == 20000 and not point["withinInterval"] for point in before)
    assert all(point["targetDate"] > point["cutoffDate"] for point in backtest["points"])


def test_a_steady_market_is_reliable_and_a_scattered_one_is_not():
    steady = forecast_market(_steady(10000), NOW)
    assert steady["reliability"]["level"] == "high"
    assert steady["backtest"]["mape"] <= 5
    assert steady["backtest"]["intervalCoverage"] == 100.0

    scattered = [_sale(day, (1000, 5000, 60000)[day % 3]) for day in range(180)]
    assert forecast_market(scattered, NOW)["reliability"]["level"] == "low"


def test_extreme_price_is_flagged_and_existing_fields_stay_available():
    items = [_sale(7 - index, 1000 + index * 50) for index in range(7)] + [_sale(0, 10000)]

    result = forecast_market(items, NOW)

    assert result["quality"]["outlierCount"] == 1
    assert result["quality"]["usedCount"] == 7
    assert len(result["price_trends"]) == 8
    assert len(result["daily_trends"]) == 7
    assert [row["price"] for row in result["price_trends"] if row["isOutlier"]] == [10000]
    assert result["confidence_interval"] == result["prediction_interval"]


def test_small_and_empty_results():
    result = forecast_market([_sale(1, 1000), _sale(2, 1500)], NOW)
    assert len(result["segments"]) == 1
    assert result["reliability"]["level"] == "low"
    assert forecast_market([], NOW) is None
    assert forecast_market([_sale(200, 1000), _sale(1, 0)], NOW) is None
