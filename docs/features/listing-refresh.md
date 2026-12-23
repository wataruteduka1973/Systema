# Automatic Listing Refresh

## Purpose

Follow each tracked listing on its own public page as its end approaches, so ending-soon alerts are
not missed and the final price is recorded. Before this, a watch item changed only when it appeared
in a search result, and a seller listing only when its owner pressed 公開情報を更新.

## Targets

- Watch items in `active` status and seller listings in `draft`/`active` status, owned by an active
  user. Anonymous session watches are not refreshed.
- Only `https://auctions.yahoo.co.jp/jp/auction/<id>` pages. PayPay Flea Market URLs have no
  supported detail page and are skipped.

## Schedule

`Main/domain/listing_refresh_schedule.py` decides what is due:

| Time left | Interval |
|---|---|
| up to 1 hour | 10 minutes |
| up to 3 hours | 30 minutes |
| up to 24 hours | 3 hours |
| more, or unknown | 12 hours |
| just ended | at the next wake-up |

- A newly watched item is fetched at the next wake-up. A watch item updated by a search, or a seller
  listing refreshed by hand, counts as just refreshed.
- A failed fetch keeps the stored data and backs off from 10 minutes, doubling up to 24 hours. After
  8 failures an item with no known end, or one that ended over 3 days ago, is no longer tried. A
  search hit (watch item) or manual refresh (seller listing) resets the count. From 3 failures the
  watch card says that automatic refresh is delayed.

## Request limits

- One request per URL per run, even when several users or a seller listing share it; no HTTP retry.
- At most `SYSTEMA_LISTING_REFRESH_MAX_PER_RUN` pages per run (default 30), 2 seconds apart, soonest
  end first. The rest stay due and go in the next run (`deferred` in the summary).
- Three failures in a row stop the run with a nonzero exit, recorded in `ErrorLog` as
  `scheduled_listing_refresh`.
- `SYSTEMA_LISTING_REFRESH_INTERVAL_SECONDS` (default 600) is the wake-up interval; 0 turns it off.

## Execution

`manage.py refresh_listings` is the job. The in-app scheduler runs it between hourly `run_alerts`
runs in the same thread, and both use the same job lock, so they never overlap (ADR 0006). While a
long `run_alerts` is running, page refreshes wait for it. They run only while the scheduler runs.

## What is stored

- **Watch item**: title, price, bids, exact `ends_at`, and a price snapshot. The buy decision is
  recalculated from the stored market median and the inputs kept at the last search or registration
  (`shipping_fee`, `is_fixed_price`, `market_sales_count`). Drop, ending and alert-rule
  notifications work as after a search.
- **Ended watch item**: moves to `ended`, `current_price` is the final price and `outcome` is `sold`
  (it had bids) or `unsold`. One `watch_ended` notification is sent. The public page does not prove
  that a deal was completed.
- **Seller listing**: the same as a manual refresh, including the snapshot. Ending never records a
  sale (`seller-management.md`).
- A watch removed or decided, or a seller listing edited, while its page was being fetched is left
  alone.

## Related Files

- `Main/domain/listing_refresh_schedule.py`, `Main/services/listing_refresh.py`
- `Main/management/commands/refresh_listings.py`, `Main/services/alert_scheduler.py`
- `Main/services/watchlist.py` (`apply_watch_observation`)
- `Main/services/seller_listings.py` (`apply_seller_observation`)
- `Main/scraping/seller_listing.py`, `Main/services/notifications.py`
- `Main/models/watchitem.py`, `Main/models/sellerlisting.py`, `Main/migrations/0028_listing_auto_refresh.py`
- `Main/static/JS/Deep_Analysis_now.js`（検索）
- `Main/static/JS/TargetResults.js`（結果カード）
- `Main/static/JS/TargetWatchlist.js`（ウォッチリスト）
- `tests/unit/test_listing_refresh_schedule.py`, `tests/integration/test_listing_refresh.py`

## Verification

Run `python manage.py verify --feature listing-refresh`. Tests pass a fake `fetch`; never contact
Yahoo from tests.
