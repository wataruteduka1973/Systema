# Market Forecast and Backtest

## Purpose

Show the current market price of a product, how it moved, the range expected 30 days later, and how
well the same method would have done in the past.

## Data

- `search_closed_history` reads closed sales across the whole period Yahoo keeps (about 180 days).
  Results are ordered by end date, so the two newest pages of a popular keyword span only 2–5 days.
  It reads the newest page and up to 7 more spread evenly over the rest (100 sales each).
- A keyword with few sales reads only the pages that exist. Positions above 14,000 are not requested
  because Yahoo refuses them, so very common keywords cover a shorter period.
- Later pages are not retried. A failed page, or 15 seconds in total, ends the sampling and the
  analysis uses what was read. Only the first page must succeed. This keeps the request inside
  gunicorn's 30-second limit.
- It runs only when the user asks for a forecast. Market search, saved searches and target analysis
  still read two pages.

## Method (`Main/services/market_forecast.py`)

- **Price**: sale price plus shipping when known.
- **Choices**: every category (up to 5, 10 or more sales) and condition (5 or more sales) is analysed
  in one response (`segments`), so the page switches without contacting Yahoo again.
- **Default choice**: junk excluded, and only the largest category plus categories whose median is
  within half to double of it. Yahoo splits one product over auction and flea-market categories,
  while cases, batteries and ear pads sit in others and used to pull the median down. Accessories
  filed under the product's own category cannot be separated.
- **Current price**: median of the last 30 days, or of the 10 newest sales when there are fewer.
- **30 days later**: the same price with a range. No trend is extrapolated. The range grows with the
  price spread and with a small sample.
- **Past move**: median now against 60–120 days before. Shown as a fact, not used in the forecast.
- **Outliers**: judged within each 30-day stretch. Fences over the whole period would discard a real
  price move.
- **Backtest**: repeats the forecast at up to 8 past dates with only the sales known then, and
  compares with the median 20–45 days later (sampled pages leave gaps).
- **Reliability**: low / medium / high from the sample size, the price range and the backtest.

## Why there is no trend line

Compared on 2026-12-23 with real closed sales of 8 keywords (game console, phone, watch, camera,
trading card, vacuum cleaner, headphones):

| Method | Mean error of the median about 30 days later | Actual inside the range |
|---|---|---|
| Former: line through the newest 200 sales | 71% | 32% |
| Now: 30-day median, separated categories (60 dates) | 8.9% | 80% |

With the same long history, extrapolating a line (11–13%) was no better than the recent median
(9–10%). The range width was tuned on this same data, so other products may differ; the page
therefore shows each product's own backtest. Products whose price moves steadily are followed with a
delay.

## API

`GET prediction_market` returns the default choice at the top level and all choices in `segments`.
`predicted_price`, `prediction_interval`, `confidence_interval`, `moving_average`, `daily_trends`,
`price_trends`, `quality` and `backtest` remain. `backtest.directionAccuracy`,
`points[].directionCorrect` and `quality.trendPercent30Days` were removed: they described the trend
line that no longer exists.

## Related Files

- `Main/services/market_forecast.py`
- `Main/infrastructure/marketplaces/yahoo.py` (`search_closed_history`)
- `Main/views/utils.py` (`scrape_closed_history`, `prediction_market_logic`)
- `Main/templates/Deep_Analysis.html`, `Main/static/JS/MarketPrediction.js`
- `tests/unit/test_market_forecast.py`, `tests/unit/test_yahoo_marketplace.py`
- `tests/e2e/test_market_analysis_browser.py`

The UI lives on the merged market analysis page; see `price-analysis.md`.

## Verification

Run `python manage.py verify --feature prediction`. Use deterministic dated sales; never contact
Yahoo from tests.
