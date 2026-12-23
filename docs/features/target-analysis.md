# Target Analysis

## Purpose

Compare current listings with the closed-auction market and identify buying opportunities.

## Behavior

- Searches closed and current data for one keyword.
- Calculates the closed-price median and market statistics.
- Judges each listing against comparable sales only; see "Comparable market and buy decision".
- Adds market difference, condition, and buying-decision data to current items.
- Allows two to four current items to be compared side by side.
- Owns the Systema watchlist workflow.
- Keeps owner-scoped watch decisions as notes, priorities, and lifecycle states without allowing observation refreshes to overwrite them.
- Records price, bid, remaining-time, and condition snapshots on registration and meaningful observation changes.
- Shows price-history analysis including observation count, trend, minimum/maximum price, bid change, and market-median discount; one observation is reported as insufficient data rather than a trend.
- Separates active, purchased, skipped, ended, and archived buying candidates with status and priority filters.
- Uses one integrated form for keyword and all target-analysis criteria.
- The keyword is the saved condition's display name; the UI does not ask for a separate title.
- The related-feature links, criteria, action, and frequent-word aid share one card.
- Submitting the form by button or Enter starts the same target-analysis flow and shows a loading state until completion.
- Authenticated users can inspect, edit, delete, and rerun their owner-scoped saved conditions without leaving target analysis; rerun results refresh the median and result cards in place.
- Authenticated users automatically save the complete criteria and execute it as a saved search, so the same displayed result remains available on the profile; the keyword is the default name, and an existing same-named condition is updated instead of duplicated.
- Profile creation and rerun use the same complete target-analysis criteria contract without involving market search.
- Saved-search execution persists the exact displayed recommendation result for profile-page revisits.
- Target search orchestration lives in `Main/services/market_search.py` and accepts criteria,
  owner, marketplace provider, repository, trigger, and saved-search context explicitly. It has no
  `HttpRequest`, `JsonResponse`, or `RequestFactory` dependency. The web adapter maps its result and
  privacy-safe failure state to the existing JSON/status contract.
- Closed and current runs are saved separately. If current acquisition or processing fails after a
  closed success, the closed run remains successful and a distinct failed current run is recorded;
  watch refresh runs once per enriched current recommendation after both successful saves.

- Current-listing items and `recommend_items` carry an optional `imageUrl` (an https `*.yimg.jp` URL or
  ""). It is additive; existing keys are unchanged. The top page reuses `recommend_items` for its
  recommendation cards (`docs/features/recommendations.md`).

## Comparable market and buy decision

One keyword mixes different products (a console and its games), so the overall median
(`medianPrice`, unchanged and still shown above the results) is not used to judge a listing.

- **Facts from Yahoo.** The search page's `__NEXT_DATA__` supplies category, seller-selected
  condition, shipping fee and fixed-price flag. They travel as optional
  `MarketListingObservation` fields, need no extra request, and stay ""/null when missing
  (the HTML-card fallback has none).
- **Condition.** The seller-selected condition wins over title words, except that a title saying
  junk/broken is always junk. Condition filters in market search use the same rule. Rows loaded
  from saved history still use title words, because `scraping` does not store the condition.
- **Comparable sales** (`Main/domain/comparable_market.py`): same leaf category, then the same
  condition when at least 5 such sales exist, otherwise mixed conditions. Junk sales are excluded.
  When the category is known it never widens to the whole result, even with no sales: that mixes
  products again. Without category data the whole result is used.
- **Shipping.** Listings and sales are compared as price + known shipping (`totalPrice`). Unknown
  shipping is left out and the card says so. The displayed price stays the listing price.
- **Few sales.** Under 5 comparable sales the best result is 検討候補; with none it is 判定材料不足.
- **Auctions** (anything not known to be fixed-price): a current bid is not a purchase price.
  At or below market it is `undecided` (価格未確定) with more than 24 hours left, or with more than
  one hour left and a price under 50% of the market. Otherwise, until the last hour, the best result
  is 買い時 and the reason warns that bidding may raise it. Above market it is 様子見 as before.
- `undecided` scores 55 (between 検討候補 and 様子見), is never a top-page recommendation, and never
  matches the 割安率 or 購入上限内 alerts.
- Each item keeps `marketMedian` (now its comparable median, 0 when there is none) and adds
  `marketEvidence` (`basis`, `label`, `count`), `shippingFee`, `totalPrice`, `isFixedPrice` and
  `categoryName`. Watch registration and refresh use the same decision.

Known limits: broad leaf categories (accessories) still mix products. Market search's 相場比 column
still uses the overall saved median, because saved rows have no category; changing that needs a
schema migration.
Stored snapshots and watch items keep the old decision until their next refresh.

## Result cards

Current listings are shown as image cards (`#targetResults`, `Main/static/CSS/target-results.css`;
the top-page recommendations reuse the same component) instead of the former table. Each card keeps every former column:
- comparison checkbox
- name, linked to the listing
- condition and buy decision with score and reason
- current price
- bids
- remaining time
- listing link
- watch button

It adds the image, shipping, the comparable median with its evidence line, and the market
difference chip (`相場比 ±N%`, hidden while the price is undecided). Images
follow the server rule (https `*.yimg.jp` only, re-checked in JS). They load with
`referrerpolicy="no-referrer"` and fall back to "画像なし" when missing or failing.

The grid is responsive: about four cards per row on desktop, and on phones (<576px) a horizontal
card with a 104px image so several listings fit on one screen. Card text is set with
`textContent`, and listing links accept only http(s) URLs.

Opening the page with `?budget=<watch id>` (market search's 仕入れ予算 button) opens that owned
watch item's purchase-budget editor once the watchlist has loaded; unknown ids are ignored.

The result header and the empty-result message appear only after a search; reloading the
watchlist re-renders cards (watch state) only once a result exists.

## Watchlist cards

The watchlist uses the same card component (`#watchlistCards`). Each card keeps every former table
column:
- name
- current price, with the change since it was added (`追加時から ±¥N`)
- price when added
- history analysis (trend, observations, lowest price, market difference)
- buy decision and its reason
- decision management (priority, status, category, note)
- last check
- actions: purchase limit and profit, history, remove watch

It adds the image (`WatchItem.primary_image_url`, API `imageUrl`), the condition, status and
priority badges, the median, the bids and the saved note.

The decision editor sits in a collapsible "判断を編集" section. "履歴" opens the last 10 snapshots
inside the card. "購入上限・利益" opens the existing editor above the list and scrolls to it.
Watch items registered before image support show "画像なし" until a search refreshes them.

## Related Files

- `Main/templates/Deep_Analysis_now.html`
- `Main/static/JS/Deep_Analysis_now.js`（検索）
- `Main/static/JS/TargetResults.js`（結果カード）
- `Main/static/JS/TargetWatchlist.js`（ウォッチリスト）
- `Main/static/JS/MarketComparison.js` (side-by-side comparison; used only on this page)
- `Main/static/CSS/target-results.css`
- `Main/views/utils.py` (`complex_market_data_logic`)
- `Main/services/market_statistics.py`
- `Main/services/market_search.py`
- `Main/services/marketplace.py`
- `Main/domain/buying_opportunity.py`
- `Main/domain/comparable_market.py`
- `Main/services/watchlist.py`
- `Main/services/watchlist_analysis.py`
- `Main/models/watchitem.py`, `Main/migrations/0023_watch_item_primary_image.py`
- `Main/migrations/0015_watchlist_phase2.py`
- `tests/integration/test_api.py`
- `tests/unit/test_watchlist_analysis.py`
- `tests/unit/test_buying_opportunity.py`
- `tests/unit/test_market_statistics.py`
- `tests/unit/test_market_search_usecase.py`
- `tests/e2e/test_target_result_cards_browser.py`
- `tests/e2e/test_watchlist_cards_browser.py`
- `tests/integration/test_watchlist_images.py`
- `tests/e2e/test_target_search_watch_browser.py`

## Product Decision

Market comparison is centralized here. See `docs/decisions/0002-centralize-market-comparison.md`.

将来の市場横断比較は[ADR 0003](../decisions/0003-market-identity-and-observation-contract.md)、
金額・評価履歴は[ADR 0004](../decisions/0004-money-fx-and-evaluation-contract.md)に従う。
既存JPY計算とsnapshot version=1は維持し、新Money/FXと物理モデルは後続で実装する。

## Verification

Use mocked scraper results or fixtures. Verify market statistics, comparison labels, buying decisions, unknown remaining time, watchlist ownership, user-managed-field preservation, snapshot creation, history analysis, and insufficient-data behavior.

## Phase 3C purchase decisions

Authenticated watch rows provide a purchase-budget editor and reusable private cost settings. Empty costs mean unknown; zero must be entered explicitly. The editor supports manual sale price with evidence note or an owned retained closed-search median, and shows references, evidence count, observation time and unknown sale period. Existing buying labels remain price-comparison labels.

Saving calculates target-profit purchase limit and expected profit on the server, retaining the exact observation and assumptions. A later template change has no effect on saved decisions. Purchase conversion copies the last decision and locks further edits; changed actual acquisition price is used by the inventory simulator without rewriting the original judgment. Read-only rendering of original decisions is shared with inventory and seller pages. No automatic purchase, alert, or live evidence retrieval is added.

Related files: `Main/domain/purchase_budget.py`, `Main/services/purchase_budget.py`, `Main/models/purchasebudget.py`, `Main/static/JS/PurchaseBudget.js`, `Main/migrations/0018_purchase_budget_phase3c.py`, `tests/unit/test_purchase_budget.py`, `tests/integration/test_purchase_budget.py`.

Verification: `python manage.py verify --feature purchase-budget`. Include unknown/zero, rounding, negative profit, limits, ownership/CSRF, evidence-copy retention, default changes, idempotent conversion, and seller unknown-cost propagation.
