"""Refresh tracked watch items and seller listings from their own public pages.

One page per URL per run, spaced out and capped, most urgent first. HTTP never happens inside a
database transaction, and every observation is applied by the owning service under a row lock.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from time import sleep

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from Main.domain.listing_refresh_schedule import is_listing_refresh_due
from Main.domain.seller_listing import normalize_listing_url
from Main.models.sellerlisting import SellerListing
from Main.models.watchitem import WatchItem
from Main.scraping.seller_listing import ListingObservation, ListingParseError, fetch_listing
from Main.services.exceptions import ExternalServiceError
from Main.services.seller_listings import ListingConflictError, apply_seller_observation
from Main.services.watchlist import apply_watch_observation

FETCH_SPACING_SECONDS = 2.0
# Yahoo is probably unreachable, blocking or changed: stop instead of trying every listing.
MAX_CONSECUTIVE_FAILURES = 3


@dataclass
class _Target:
    url: str
    ends_at: datetime | None
    watches: list[WatchItem] = field(default_factory=list)
    sellers: list[SellerListing] = field(default_factory=list)


@dataclass
class RefreshSummary:
    refreshed: int = 0
    failed: int = 0
    ended: int = 0
    deferred: int = 0
    stopped: bool = False


def _due_targets(now: datetime) -> list[_Target]:
    targets: dict[str, _Target] = {}

    def target_for(item: WatchItem | SellerListing) -> _Target | None:
        try:
            url, _ = normalize_listing_url(item.url)
        except ValueError:
            return None  # e.g. PayPay Flea Market, which has no supported detail page.
        target = targets.setdefault(url, _Target(url=url, ends_at=item.ends_at))
        if item.ends_at is not None:
            target.ends_at = min(target.ends_at or item.ends_at, item.ends_at)
        return target

    for watch in WatchItem.objects.filter(user__is_active=True, lifecycle_status="active"):
        if is_listing_refresh_due(
            now,
            ends_at=watch.ends_at,
            last_attempt_at=watch.refresh_attempted_at,
            failures=watch.refresh_failures,
        ):
            if (target := target_for(watch)) is not None:
                target.watches.append(watch)
    for seller in SellerListing.objects.filter(
        user__is_active=True, status__in=("draft", "active")
    ).select_related("user"):
        attempts = [
            at for at in (seller.refresh_attempted_at, seller.last_checked_at) if at is not None
        ]
        if is_listing_refresh_due(
            now,
            ends_at=seller.ends_at,
            last_attempt_at=max(attempts, default=None),
            failures=seller.refresh_failures,
        ):
            if (target := target_for(seller)) is not None:
                target.sellers.append(seller)
    # Soonest (or already past) end first; unknown ends last.
    return sorted(
        targets.values(), key=lambda target: (target.ends_at is None, target.ends_at or now)
    )


def _apply(target: _Target, observation: ListingObservation) -> None:
    for watch in target.watches:
        apply_watch_observation(watch.pk, observation)
    for seller in target.sellers:
        try:
            apply_seller_observation(
                seller.user, seller.pk, observation, expected_updated_at=seller.updated_at
            )
        except (ListingConflictError, SellerListing.DoesNotExist):
            continue  # Edited or deleted while fetching; the next run sees the new state.


def _record_failure(target: _Target) -> None:
    # update() leaves updated_at alone, so a failed fetch never conflicts with a user's edit.
    values = {"refresh_attempted_at": timezone.now(), "refresh_failures": F("refresh_failures") + 1}
    WatchItem.objects.filter(pk__in=[item.pk for item in target.watches]).update(**values)
    SellerListing.objects.filter(pk__in=[item.pk for item in target.sellers]).update(**values)


def refresh_due_listings(
    *,
    fetch: Callable[[str], ListingObservation] = fetch_listing,
    pause: Callable[[float], None] | None = None,
    before_unit: Callable[[], None] = lambda: None,
    summary: RefreshSummary | None = None,
) -> RefreshSummary:
    """Fetch every due listing up to the per-run cap. `before_unit` may raise to stop early."""
    summary = summary if summary is not None else RefreshSummary()
    targets = _due_targets(timezone.now())
    limit = settings.LISTING_REFRESH_MAX_PER_RUN
    summary.deferred = max(0, len(targets) - limit)
    consecutive_failures = 0
    for index, target in enumerate(targets[:limit]):
        before_unit()
        if index:
            (pause or sleep)(FETCH_SPACING_SECONDS)
        try:
            observation = fetch(target.url)
        except (ExternalServiceError, ListingParseError):
            _record_failure(target)
            summary.failed += 1
            consecutive_failures += 1
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                summary.stopped = True
                break
            continue
        consecutive_failures = 0
        _apply(target, observation)
        summary.refreshed += 1
        summary.ended += int(observation.status == "ended")
    return summary
