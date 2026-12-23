"""Refresh watch items and seller listings that are due, soonest end first."""

from __future__ import annotations

from time import monotonic
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from Main.services.job_lock import (
    JOB_ALREADY_RUNNING_EXIT_CODE,
    JobAlreadyRunning,
    alert_job_lock,
)
from Main.services.listing_refresh import RefreshSummary, refresh_due_listings

DEFAULT_MAX_RUNTIME_SECONDS = 300


class TimeBudgetExhausted(Exception):
    pass


class Command(BaseCommand):
    help = (
        "Fetch the public pages of due watch items and seller listings. Shares the job lock with "
        "run_alerts, and exits non-zero when repeated failures stop the run."
    )

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--max-runtime-seconds", type=int, default=DEFAULT_MAX_RUNTIME_SECONDS)

    def handle(self, *args: Any, **options: Any) -> None:
        budget = options["max_runtime_seconds"]
        if budget <= 0:
            raise CommandError("--max-runtime-seconds must be positive")
        summary = RefreshSummary()
        started = monotonic()
        try:
            with alert_job_lock() as check_lock:

                def before_unit() -> None:
                    check_lock()
                    if monotonic() - started > budget:
                        raise TimeBudgetExhausted

                refresh_due_listings(before_unit=before_unit, summary=summary)
        except JobAlreadyRunning:
            raise CommandError(
                "Alert job is already running; skipped this run",
                returncode=JOB_ALREADY_RUNNING_EXIT_CODE,
            ) from None
        except TimeBudgetExhausted:
            # Not an error: what is left stays due for the next run.
            self.stderr.write(f"time budget of {budget}s reached; the rest waits for the next run")
        self.stdout.write(
            f"listings_refreshed={summary.refreshed} failed={summary.failed} "
            f"ended={summary.ended} deferred={summary.deferred}"
        )
        if summary.stopped:
            raise CommandError("stopped after repeated fetch failures")
