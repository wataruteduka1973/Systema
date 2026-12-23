from datetime import datetime, timedelta, timezone

import pytest

from Main.domain.listing_refresh_schedule import GIVE_UP_FAILURES, is_listing_refresh_due

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)


def _due(*, left=None, since=None, failures=0):
    return is_listing_refresh_due(
        NOW,
        ends_at=None if left is None else NOW + timedelta(minutes=left),
        last_attempt_at=None if since is None else NOW - timedelta(minutes=since),
        failures=failures,
    )


@pytest.mark.parametrize(
    ("left", "interval"),
    [(30, 10), (60, 10), (61, 30), (180, 30), (181, 180), (1440, 180), (1441, 720), (None, 720)],
)
def test_interval_shortens_towards_the_end(left, interval):
    assert _due(left=left, since=interval - 2)
    assert not _due(left=left, since=interval - 3)


def test_first_refresh_and_a_just_ended_listing_are_due_at_once():
    assert _due(left=5000)
    assert _due(left=-1, since=2)


def test_still_open_after_the_planned_end_is_checked_every_ten_minutes():
    assert not _due(left=-10, since=5)
    assert _due(left=-10, since=8)


def test_failures_back_off_even_near_the_end_and_are_capped_at_a_day():
    assert _due(left=30, since=8, failures=1)
    assert not _due(left=30, since=30, failures=3)
    assert _due(left=30, since=40, failures=3)
    assert _due(left=5000, since=1440, failures=100)


def test_gives_up_only_when_the_listing_is_unknown_or_long_over():
    assert not _due(since=99999, failures=GIVE_UP_FAILURES)
    assert not _due(left=-5 * 1440, since=99999, failures=GIVE_UP_FAILURES)
    assert _due(left=5000, since=99999, failures=GIVE_UP_FAILURES)
