# Systema Project Context

## Purpose

Systema is a Django application that searches Yahoo! Auctions data, stores owner-scoped search snapshots, and supports market, target, watchlist, and price analysis, seller inventory and sale results, and scheduled refresh with in-app alerts.

## Stack

- Backend: Django, Python
- UI: Django templates, Bootstrap, JavaScript
- Data: PostgreSQL for development and automated tests; SQLite is an explicit local fallback
- Tests: pytest, pytest-django and Playwright (browser E2E)

## Main Areas

| Area | Feature context |
|---|---|
| Unified market search | `docs/features/market-search.md` |
| Target analysis and comparison | `docs/features/target-analysis.md` |
| Top page recommendations | `docs/features/recommendations.md` |
| Market analysis page (stored analysis + prediction UI) | `docs/features/price-analysis.md` |
| Market prediction and backtest logic | `docs/features/market-prediction.md` |
| Authentication and profile | `docs/features/accounts.md` |
| Notification center | `docs/features/notifications.md` |
| Alert rules | `docs/features/alert-rules.md` |
| Automatic refresh of watched and listed items | `docs/features/listing-refresh.md` |
| Error capture and diagnostics | `docs/features/error-logging.md` |
| Administrator monitoring | `docs/features/admin-monitoring.md` |
| Seller, inventory and sale-outcome management | `docs/features/seller-management.md` |
| Yahoo scraping | `docs/architecture.md` and parser tests |
| Release feature roadmap | `docs/plans/release-feature-roadmap.md` |
| Planned multi-market search and overseas sourcing | `docs/features/multi-market-sourcing.md` |
| Planned domestic sourcing and overseas resale research (low priority, see below) | `docs/plans/cross-border-research-roadmap.md` |
| Planned domestic cross-market price gap detection (PayPay Flea Market is the candidate) | `docs/features/domestic-cross-market.md` |
| Planned opportunity discovery scan | `docs/features/opportunity-discovery.md` |
| Listing images (partly implemented) | `docs/features/listing-images.md` |
| Domestic expansion roadmap (D-series) | `docs/plans/domestic-expansion-roadmap.md` |
| Linux deployment (Docker Compose) and Linux development launcher | `docs/deployment-linux.md` |
| API contracts and migration | `docs/design/api.md` |
| Database schema and migration | `docs/design/database.md` |

## Design Principles

- Keep API validation in `Main/views/api.py` and application logic in services or `Main/views/utils.py`.
- Keep scraper, parser, normalization, and persistence boundaries separate.
- Scope saved searches, scraped results, and watchlists to the request owner.
- Use fixture-based parser tests; never use bulk live scraping in tests.
- Keep UI changes localized and reuse established shared navigation and Bootstrap patterns.
- Keep secrets and environment-specific values out of source control.

## Current Product Decisions

- Market search unifies closed, current, and saved-data search modes.
- Market comparison belongs to target analysis.
- Word cloud and duplicated price-distribution UI are removed.
- Target analysis owns buying-opportunity and watchlist workflows.
- Buyer watch items and seller listings are separate resources.
- Seller support starts with manual listing URL registration and never stores Yahoo credentials.
- Domestic expansion (cross-market detection with a second domestic market, per ADR 0005; Mercari was ruled out and PayPay Flea Market is an unverified candidate) is prioritized over cross-border/overseas expansion given 2025 US tariff changes and cross-border platform fees; see `docs/plans/domestic-expansion-roadmap.md`.
- Automated bidding, listing, and relisting are explicitly out of scope. Systema stays a decision-support tool; a human executes every trade.

## Work Routing

Read this file, then one matching feature document. Open only its Related Files initially. Use targeted search to expand the scope when an import, route, API contract, or test proves it necessary.
