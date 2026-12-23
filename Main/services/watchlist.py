"""ウォッチリストの保存・更新処理。"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from django.db import transaction
from django.utils import timezone

from Main.domain.auction_time import format_remaining_time, parse_duration_seconds
from Main.domain.buying_opportunity import evaluate_buying_opportunity
from Main.domain.listing_image import safe_image_url
from Main.models.watchitem import WatchItem, WatchPriceSnapshot
from Main.scraping.seller_listing import ListingObservation
from Main.services.alert_rules import evaluate_watch_alert_rules
from Main.services.notifications import notify_watch_ended, notify_watch_observation
from Main.services.ownership import RequestOwner, owner_query
from Main.services.watchlist_analysis import analyze_watch_history

ALLOWED_WATCH_HOSTS = {"auctions.yahoo.co.jp", "paypayfleamarket.yahoo.co.jp"}
LIFECYCLE_STATUSES = {"active", "purchased", "skipped", "ended", "archived"}
SNAPSHOT_MIN_INTERVAL = timedelta(minutes=15)
END_TIME_ROUNDING = timedelta(minutes=2)
MAX_REMAINING_SECONDS = 400 * 86400  # Fixed-price listings run for about a year.
REFRESH_FAILURE_NOTICE = 3


def list_watch_items(
    owner: RequestOwner,
    *,
    lifecycle_status: str | None = None,
    priority: int | None = None,
    condition: str | None = None,
) -> list[dict[str, Any]]:
    items = WatchItem.objects.filter(owner_query(owner)).prefetch_related("price_snapshots")
    if lifecycle_status:
        if lifecycle_status not in LIFECYCLE_STATUSES:
            raise ValueError("ウォッチ状態が正しくありません")
        items = items.filter(lifecycle_status=lifecycle_status)
    if priority is not None:
        if priority not in range(4):
            raise ValueError("優先度は0から3で指定してください")
        items = items.filter(priority=priority)
    if condition:
        items = items.filter(condition=condition[:20])
    return [serialize_watch_item(item) for item in items]


@transaction.atomic
def save_watch_item(payload: Mapping[str, Any], owner: RequestOwner) -> tuple[WatchItem, bool]:
    name = str(payload.get("name") or "").strip()
    url = str(payload.get("url") or "").strip()
    if not name:
        raise ValueError("商品名は必須です")
    if not is_watchable_url(url):
        raise ValueError("Yahoo!オークションの商品URLを指定してください")

    price = _non_negative_int(payload.get("currentPrice", payload.get("price")))
    median_price = _non_negative_int(payload.get("marketMedian"))
    bidding = _non_negative_int(payload.get("bidding"))
    condition = str(payload.get("condition") or "unknown")[:20]
    decision = _buy_decision(payload, price, median_price, condition)

    image_url = safe_image_url(payload.get("imageUrl"))
    defaults = {
        "name": name,
        "search_keyword": str(payload.get("searchKeyword") or "")[:255],
        "current_price": price,
        "bidding": bidding,
        "remaining_time": str(payload.get("remainingTime") or "")[:100],
        "condition": condition,
        "condition_label": str(payload.get("conditionLabel") or "未分類")[:50],
        "market_median": median_price,
        "buy_status": decision["status"],
        "buy_label": decision["label"],
        "buy_score": decision["score"],
        "buy_reason": decision["reason"],
    }
    defaults.update(_market_facts(payload))
    # Payloads without an image (older pages, the top page before images) keep the stored one.
    if image_url:
        defaults["primary_image_url"] = image_url
    item, created = WatchItem.objects.select_for_update().get_or_create(
        **owner.model_values,
        url=url,
        # An approximate end from the listing card; the first page refresh stores the exact one.
        defaults={**defaults, "added_price": price, "ends_at": _ends_at(payload)},
    )
    previous_price = item.current_price
    if not created:
        price_changed = item.current_price != price
        for field, value in defaults.items():
            setattr(item, field, value)
        if price_changed:
            item.last_price_change_at = timezone.now()
        item.save()
    snapshot = _record_snapshot(
        item,
        remaining_seconds=_optional_non_negative_int(payload.get("remainingSeconds")),
        force=created,
    )
    if not created:
        notify_watch_observation(
            item,
            previous_price=previous_price,
            remaining_seconds=_optional_non_negative_int(payload.get("remainingSeconds")),
            snapshot=snapshot,
        )
        evaluate_watch_alert_rules(
            item,
            remaining_seconds=_optional_non_negative_int(payload.get("remainingSeconds")),
        )
    return item, created


def _buy_decision(
    payload: Mapping[str, Any], price: int, median_price: int, condition: str
) -> dict[str, Any]:
    """Judge a listing the same way for searches and for watch registrations from any page."""
    remaining_seconds = _remaining(payload)
    evidence = payload.get("marketEvidence")
    return evaluate_buying_opportunity(
        price + (_optional_non_negative_int(payload.get("shippingFee")) or 0) if price else 0,
        median_price,
        condition,
        remaining_seconds,
        is_fixed_price=payload.get("isFixedPrice"),
        sales_count=evidence.get("count") if isinstance(evidence, Mapping) else None,
    )


def _remaining(payload: Mapping[str, Any]) -> Any:
    remaining_seconds = payload.get("remainingSeconds")
    if remaining_seconds is None:
        # Market search sends only the display text.
        return parse_duration_seconds(payload.get("remainingTime"))
    return remaining_seconds


def _ends_at(payload: Mapping[str, Any]) -> datetime | None:
    seconds = _remaining(payload)
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        return None
    if not 0 <= seconds <= MAX_REMAINING_SECONDS:
        return None
    return timezone.now() + timedelta(seconds=seconds)


def _market_facts(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Decision inputs to keep; pages that do not send one leave the stored value alone."""
    facts: dict[str, Any] = {}
    if "shippingFee" in payload:
        facts["shipping_fee"] = _optional_non_negative_int(payload["shippingFee"])
    if "isFixedPrice" in payload:
        fixed = payload["isFixedPrice"]
        facts["is_fixed_price"] = fixed if isinstance(fixed, bool) else None
    evidence = payload.get("marketEvidence")
    if isinstance(evidence, Mapping):
        count = _optional_non_negative_int(evidence.get("count"))
        facts["market_sales_count"] = None if count is None else min(count, 1_000_000)
    return facts


def serialize_watch_item(item: WatchItem) -> dict[str, Any]:
    price_change = item.current_price - item.added_price
    snapshots = list(item.price_snapshots.all())
    return {
        "id": item.pk,
        "name": item.name,
        "url": item.url,
        "imageUrl": item.primary_image_url,
        "searchKeyword": item.search_keyword,
        "currentPrice": item.current_price,
        "addedPrice": item.added_price,
        "priceChange": price_change,
        "bidding": item.bidding,
        "remainingTime": item.remaining_time,
        "condition": item.condition,
        "conditionLabel": item.condition_label,
        "marketMedian": item.market_median,
        "buyDecision": {
            "status": item.buy_status,
            "label": item.buy_label,
            "score": item.buy_score,
            "reason": item.buy_reason,
        },
        "note": item.note,
        "priority": item.priority,
        "category": item.category,
        "lifecycleStatus": item.lifecycle_status,
        "endsAt": item.ends_at.isoformat() if item.ends_at else None,
        "outcome": item.outcome,
        "refreshFailed": item.refresh_failures >= REFRESH_FAILURE_NOTICE,
        "endedAt": item.ended_at.isoformat() if item.ended_at else None,
        "archivedAt": item.archived_at.isoformat() if item.archived_at else None,
        "lastPriceChangeAt": (
            item.last_price_change_at.isoformat() if item.last_price_change_at else None
        ),
        "historyAnalysis": analyze_watch_history(snapshots, item.market_median),
        "createdAt": item.created_at.isoformat(),
        "lastCheckedAt": item.last_checked_at.isoformat(),
    }


@transaction.atomic
def refresh_watched_item(payload: Mapping[str, Any], owner: RequestOwner) -> bool:
    """検索結果に含まれる登録済み商品の価格と判定を更新する。"""
    url = str(payload.get("url") or "").strip()
    try:
        item = WatchItem.objects.select_for_update().get(owner_query(owner), url=url)
    except WatchItem.DoesNotExist:
        return False

    price = _non_negative_int(payload.get("price", payload.get("currentPrice")))
    median_price = _non_negative_int(payload.get("marketMedian"))
    decision = _buy_decision(
        payload, price, median_price, str(payload.get("condition") or item.condition)
    )
    previous_price = item.current_price
    price_changed = previous_price != price
    item.name = str(payload.get("name") or item.name)
    image_url = safe_image_url(payload.get("imageUrl"))
    if image_url:
        item.primary_image_url = image_url
    item.current_price = price
    item.bidding = _non_negative_int(payload.get("bidding"))
    item.remaining_time = str(payload.get("remainingTime") or "")[:100]
    item.condition = str(payload.get("condition") or item.condition)[:20]
    item.condition_label = str(payload.get("conditionLabel") or item.condition_label)[:50]
    item.market_median = median_price
    item.buy_status = decision["status"]
    item.buy_label = decision["label"]
    item.buy_score = decision["score"]
    item.buy_reason = decision["reason"]
    for field, value in _market_facts(payload).items():
        setattr(item, field, value)
    ends_at = _ends_at(payload)
    # Search results round to the minute, so a close exact end time from the page is kept.
    if ends_at and (item.ends_at is None or abs(ends_at - item.ends_at) > END_TIME_ROUNDING):
        item.ends_at = ends_at
    item.refresh_attempted_at = timezone.now()
    item.refresh_failures = 0
    if price_changed:
        item.last_price_change_at = timezone.now()
    item.save()
    snapshot = _record_snapshot(
        item,
        remaining_seconds=_optional_non_negative_int(payload.get("remainingSeconds")),
    )
    notify_watch_observation(
        item,
        previous_price=previous_price,
        remaining_seconds=_optional_non_negative_int(payload.get("remainingSeconds")),
        snapshot=snapshot,
    )
    evaluate_watch_alert_rules(
        item,
        remaining_seconds=_optional_non_negative_int(payload.get("remainingSeconds")),
    )
    return True


@transaction.atomic
def apply_watch_observation(item_id: int, observation: ListingObservation) -> None:
    """Store the item's own page: price, bids, exact end, and the result once it has ended."""
    item = (
        WatchItem.objects.select_for_update().filter(pk=item_id, lifecycle_status="active").first()
    )
    if item is None:
        return  # Removed or decided by the user while the page was being fetched.
    now = timezone.now()
    ended = observation.status == "ended"
    remaining = 0 if ended else max(0, int((observation.ends_at - now).total_seconds()))
    previous_price = item.current_price
    item.name = observation.name
    item.current_price = observation.current_price
    item.bidding = observation.bidding
    item.ends_at = observation.ends_at
    item.remaining_time = (
        "" if ended else format_remaining_time(observation.ends_at.isoformat(), now=now)
    )
    item.refresh_attempted_at = now
    item.refresh_failures = 0
    if item.current_price != previous_price:
        item.last_price_change_at = now
    if ended:
        item.lifecycle_status = "ended"
        item.ended_at = min(observation.ends_at, now)
        item.outcome = "sold" if observation.bidding else "unsold"
    else:
        decision = _buy_decision(
            {
                "remainingSeconds": remaining,
                "shippingFee": item.shipping_fee,
                "isFixedPrice": item.is_fixed_price,
                "marketEvidence": {"count": item.market_sales_count},
            },
            item.current_price,
            item.market_median,
            item.condition,
        )
        item.buy_status = decision["status"]
        item.buy_label = decision["label"]
        item.buy_score = decision["score"]
        item.buy_reason = decision["reason"]
    item.save()
    snapshot = _record_snapshot(item, remaining_seconds=remaining, force=ended)
    if ended:
        notify_watch_ended(item)
        return
    notify_watch_observation(
        item, previous_price=previous_price, remaining_seconds=remaining, snapshot=snapshot
    )
    evaluate_watch_alert_rules(item, remaining_seconds=remaining)


@transaction.atomic
def update_watch_item(
    item_id: int, payload: Mapping[str, Any], owner: RequestOwner
) -> WatchItem | None:
    try:
        item = WatchItem.objects.select_for_update().get(owner_query(owner), pk=item_id)
    except WatchItem.DoesNotExist:
        return None

    if "note" in payload:
        item.note = str(payload["note"] or "")[:2000]
    if "category" in payload:
        item.category = str(payload["category"] or "").strip()[:100]
    if "priority" in payload:
        item.priority = _priority_value(payload["priority"])
    if "lifecycleStatus" in payload:
        lifecycle_status = str(payload["lifecycleStatus"])
        if lifecycle_status not in LIFECYCLE_STATUSES:
            raise ValueError("ウォッチ状態が正しくありません")
        now = timezone.now()
        item.lifecycle_status = lifecycle_status
        if lifecycle_status == "ended" and item.ended_at is None:
            item.ended_at = now
        if lifecycle_status == "archived":
            item.archived_at = item.archived_at or now
        else:
            item.archived_at = None
    item.save()
    return item


def serialize_watch_snapshots(item: WatchItem) -> dict[str, Any]:
    snapshots = list(item.price_snapshots.all())
    return {
        "itemId": item.pk,
        "snapshots": [
            {
                "price": snapshot.price,
                "bidding": snapshot.bidding,
                "remainingSeconds": snapshot.remaining_seconds,
                "condition": snapshot.condition,
                "observedAt": snapshot.observed_at.isoformat(),
            }
            for snapshot in snapshots
        ],
        "analysis": analyze_watch_history(snapshots, item.market_median),
    }


def _record_snapshot(
    item: WatchItem, *, remaining_seconds: int | None, force: bool = False
) -> WatchPriceSnapshot | None:
    latest = item.price_snapshots.order_by("-observed_at", "-pk").first()
    significant_change = (
        latest is None
        or latest.price != item.current_price
        or latest.bidding != item.bidding
        or latest.condition != item.condition
    )
    interval_elapsed = (
        latest is not None and timezone.now() - latest.observed_at >= SNAPSHOT_MIN_INTERVAL
    )
    if force or significant_change or interval_elapsed:
        return WatchPriceSnapshot.objects.create(
            watch_item=item,
            price=item.current_price,
            bidding=item.bidding,
            remaining_seconds=remaining_seconds,
            condition=item.condition,
        )
    return None


def is_watchable_url(value: str) -> bool:
    """Whether a listing URL points at an allowed Yahoo! Auctions / PayPay Flea Market host."""
    parsed = urlparse(value)
    return parsed.scheme in {"http", "https"} and parsed.hostname in ALLOWED_WATCH_HOSTS


def _non_negative_int(value: object) -> int:
    if isinstance(value, bool):
        return 0
    if not isinstance(value, (int, float, str)):
        return 0
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


def _optional_non_negative_int(value: object) -> int | None:
    if value in (None, ""):
        return None
    return _non_negative_int(value)


def _priority_value(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("優先度は0から3で指定してください")
    try:
        priority = int(str(value))
    except (TypeError, ValueError) as error:
        raise ValueError("優先度は0から3で指定してください") from error
    if priority not in range(4):
        raise ValueError("優先度は0から3で指定してください")
    return priority
