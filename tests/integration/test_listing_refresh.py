"""Scheduled page refresh of watch items and seller listings; Yahoo is never contacted."""

from datetime import timedelta
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from Main.models.notification import Notification
from Main.models.sellerlisting import SellerListing
from Main.models.watchitem import WatchItem
from Main.scraping.seller_listing import ListingObservation, ListingParseError
from Main.services import listing_refresh
from Main.services.exceptions import ExternalServiceError
from Main.services.job_lock import JOB_ALREADY_RUNNING_EXIT_CODE, alert_job_lock
from Main.services.listing_refresh import refresh_due_listings
from Main.services.ownership import RequestOwner
from Main.services.watchlist import refresh_watched_item, serialize_watch_item

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.integration]

BASE = "https://auctions.yahoo.co.jp/jp/auction/"


@pytest.fixture
def owner():
    return get_user_model().objects.create_user("refresh-owner")


def _watch(user, number, **values):
    return WatchItem.objects.create(
        **{
            "user": user,
            "name": f"watch-{number}",
            "url": f"{BASE}w{number:09d}",
            "current_price": 1000,
            "added_price": 1000,
            "market_median": 10000,
            "condition": "used",
            **values,
        }
    )


def _seen(price=2000, bids=3, *, hours=2.0, status="active"):
    return ListingObservation(
        "取得した名前", price, bids, timezone.now() + timedelta(hours=hours), status
    )


def _run(fetch):
    urls = []

    def record(url):
        urls.append(url)
        result = fetch(url) if callable(fetch) else fetch
        if isinstance(result, Exception):
            raise result
        return result

    return refresh_due_listings(fetch=record, pause=lambda seconds: None), urls


def test_active_watch_is_updated_and_judged_with_its_stored_inputs(owner):
    watch = _watch(owner, 1, shipping_fee=2000, is_fixed_price=True, market_sales_count=9)

    summary, _ = _run(_seen(price=6000, hours=48))

    watch.refresh_from_db()
    assert (summary.refreshed, summary.ended) == (1, 0)
    assert (watch.name, watch.current_price, watch.bidding) == ("取得した名前", 6000, 3)
    assert watch.buy_status == "buy"  # 6000 + 2000 shipping is 80% of the market.
    assert watch.ends_at is not None and watch.lifecycle_status == "active"
    assert watch.price_snapshots.count() == 1
    assert _run(_seen())[1] == []  # Not due again right away.


def test_last_hour_refresh_notifies_the_owner_once(owner):
    _watch(owner, 1)
    _run(_seen(hours=0.5))
    WatchItem.objects.update(refresh_attempted_at=timezone.now() - timedelta(minutes=10))
    _run(_seen(hours=0.3))
    assert Notification.objects.filter(event_type="watch_ending_now").count() == 1


@pytest.mark.parametrize(
    ("bids", "outcome", "text"), [(4, "sold", "7,500円"), (0, "unsold", "入札がないまま")]
)
def test_ended_watch_records_the_result_and_leaves_the_queue(owner, bids, outcome, text):
    watch = _watch(owner, 1, ends_at=timezone.now() - timedelta(minutes=1))

    summary, _ = _run(_seen(7500, bids, hours=-0.01, status="ended"))

    watch.refresh_from_db()
    data = serialize_watch_item(watch)
    assert summary.ended == 1
    assert (data["lifecycleStatus"], data["outcome"], data["currentPrice"]) == (
        "ended",
        outcome,
        7500,
    )
    [notification] = Notification.objects.filter(user=owner)
    assert notification.event_type == "watch_ended"
    assert text in notification.message
    assert _run(_seen())[1] == []


def test_only_supported_active_owned_targets_are_fetched(owner):
    inactive = get_user_model().objects.create_user("refresh-inactive", is_active=False)
    _watch(owner, 1, lifecycle_status="skipped")
    _watch(owner, 2, url="https://paypayfleamarket.yahoo.co.jp/item/z123456789")
    _watch(None, 3, session_key="anonymous")
    _watch(inactive, 4)
    assert _run(_seen())[1] == []


def test_a_url_shared_by_users_and_a_seller_is_fetched_once(owner):
    other = get_user_model().objects.create_user("refresh-other")
    watches = [_watch(user, 1) for user in (owner, other)]
    seller = SellerListing.objects.create(
        user=owner, external_listing_id="w000000001", url=f"{BASE}w000000001", name="出品"
    )

    summary, urls = _run(_seen(price=3000))

    assert urls == [f"{BASE}w000000001"]
    assert summary.refreshed == 1
    for item in (*watches, seller):
        item.refresh_from_db()
        assert item.current_price == 3000
    assert seller.status == "active"
    assert seller.snapshots.count() == 1


def test_soonest_end_goes_first_and_the_cap_defers_the_rest(owner, settings):
    settings.LISTING_REFRESH_MAX_PER_RUN = 2
    now = timezone.now()
    _watch(owner, 1)
    _watch(owner, 2, ends_at=now + timedelta(days=2))
    _watch(owner, 3, ends_at=now + timedelta(minutes=20))

    summary, urls = _run(_seen())

    assert [url[-1] for url in urls] == ["3", "2"]
    assert summary.deferred == 1


def test_failure_keeps_data_backs_off_and_a_search_resets_it(owner):
    watch = _watch(owner, 1)
    before = watch.updated_at

    summary, _ = _run(ListingParseError("private"))

    watch.refresh_from_db()
    assert (summary.failed, summary.stopped) == (1, False)
    assert (watch.current_price, watch.refresh_failures) == (1000, 1)
    assert watch.updated_at == before
    assert _run(_seen())[1] == []

    refresh_watched_item(
        {"url": watch.url, "price": 1500, "remainingSeconds": 7200},
        RequestOwner(user=owner, session_key=""),
    )
    watch.refresh_from_db()
    assert watch.refresh_failures == 0
    assert watch.ends_at is not None


def test_repeated_failures_stop_the_run(owner):
    for number in range(5):
        _watch(owner, number)
    summary, urls = _run(ExternalServiceError("down"))
    assert len(urls) == 3
    assert summary.stopped is True


def test_changes_made_during_the_fetch_are_not_overwritten(owner):
    watch = _watch(owner, 1)
    seller = SellerListing.objects.create(
        user=owner, external_listing_id="w000000002", url=f"{BASE}w000000002", name="出品"
    )

    def fetch(url):
        WatchItem.objects.filter(pk=watch.pk).update(lifecycle_status="purchased")
        item = SellerListing.objects.get(pk=seller.pk)
        item.note = "編集中"
        item.save()
        return _seen(price=9999)

    _run(fetch)

    watch.refresh_from_db()
    seller.refresh_from_db()
    assert (watch.current_price, watch.lifecycle_status) == (1000, "purchased")
    assert (seller.current_price, seller.note) == (0, "編集中")


def test_command_reports_summary_lock_and_failure(owner, settings, tmp_path, monkeypatch):
    settings.BASE_DIR = tmp_path
    monkeypatch.setattr(listing_refresh, "sleep", lambda seconds: None)
    output = StringIO()
    call_command("refresh_listings", stdout=output)
    assert output.getvalue() == "listings_refreshed=0 failed=0 ended=0 deferred=0\n"

    with alert_job_lock():
        with pytest.raises(CommandError) as raised:
            call_command("refresh_listings", stdout=StringIO())
    assert raised.value.returncode == JOB_ALREADY_RUNNING_EXIT_CODE

    with pytest.raises(CommandError, match="must be positive"):
        call_command("refresh_listings", max_runtime_seconds=0)
