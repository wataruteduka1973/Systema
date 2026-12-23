"""When a tracked listing's own page is fetched again. No DB or external I/O.

The closer the end, the shorter the interval, so most listings cost a few requests a day and only
the last hour is followed closely. The scheduler wakes about every ten minutes.
"""

from __future__ import annotations

from datetime import datetime, timedelta

# (time left up to, interval); listings further away use FAR_INTERVAL.
INTERVALS = (
    (timedelta(hours=1), timedelta(minutes=10)),
    (timedelta(hours=3), timedelta(minutes=30)),
    (timedelta(hours=24), timedelta(hours=3)),
)
FAR_INTERVAL = timedelta(hours=12)
# The page still says "open" after the planned end (automatic extension not shown yet).
AFTER_END_INTERVAL = timedelta(minutes=10)
# Ticks are not exact, so a listing fetched late in one run is still due in the matching later run.
TOLERANCE = timedelta(minutes=2)
FAILURE_BACKOFF = timedelta(minutes=10)
MAX_FAILURE_BACKOFF = timedelta(hours=24)
GIVE_UP_FAILURES = 8
GIVE_UP_AFTER_END = timedelta(days=3)


def is_listing_refresh_due(
    now: datetime,
    *,
    ends_at: datetime | None,
    last_attempt_at: datetime | None,
    failures: int = 0,
) -> bool:
    if failures >= GIVE_UP_FAILURES and (ends_at is None or now - ends_at > GIVE_UP_AFTER_END):
        return False  # Deleted or unreadable; a successful search or manual refresh resets this.
    if last_attempt_at is None:
        return True
    if failures:
        wait = min(FAILURE_BACKOFF * 2 ** min(failures - 1, 10), MAX_FAILURE_BACKOFF)
    elif ends_at is not None and last_attempt_at < ends_at <= now:
        return True  # Ended since the last look: record the result at the next wake-up.
    else:
        wait = _interval(ends_at - now if ends_at is not None else None)
    return now >= last_attempt_at + wait - TOLERANCE


def _interval(remaining: timedelta | None) -> timedelta:
    if remaining is None:
        return FAR_INTERVAL
    if remaining <= timedelta(0):
        return AFTER_END_INTERVAL
    return next((interval for limit, interval in INTERVALS if remaining <= limit), FAR_INTERVAL)
