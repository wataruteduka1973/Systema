import pytest
from django.contrib.auth import get_user_model

from Main.services.ownership import RequestOwner
from Main.services.watchlist import refresh_watched_item, save_watch_item

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


def _payload(**extra):
    return {
        "name": "一円スタートのカメラ",
        "url": "https://auctions.yahoo.co.jp/jp/auction/w20000001",
        "currentPrice": 1,
        "marketMedian": 50000,
        "condition": "used",
        **extra,
    }


def _owner():
    return RequestOwner(user=get_user_model().objects.create_user("decision"), session_key="")


def test_registration_from_display_text_does_not_call_a_forming_price_a_bargain():
    item, _ = save_watch_item(_payload(remainingTime="3日2時間"), _owner())
    assert (item.buy_status, item.buy_label) == ("undecided", "価格未確定")


def test_shipping_and_sales_count_reach_the_watch_decision():
    owner = _owner()
    fixed = {"isFixedPrice": True, "remainingTime": "3日"}
    item, _ = save_watch_item(_payload(currentPrice=34000, shippingFee=2000, **fixed), owner)
    assert (item.buy_status, item.current_price) == ("buy", 34000)

    save_watch_item(_payload(currentPrice=34000, marketEvidence={"count": 2}, **fixed), owner)
    item.refresh_from_db()
    assert item.buy_status == "consider"


def test_search_refresh_replaces_an_undecided_result_near_the_end():
    owner = _owner()
    item, _ = save_watch_item(_payload(remainingSeconds=259200), owner)

    refresh_watched_item(_payload(currentPrice=30000, remainingSeconds=1800), owner)

    item.refresh_from_db()
    assert item.buy_status == "strong_buy"
