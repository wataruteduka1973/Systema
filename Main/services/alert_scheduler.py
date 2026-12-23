"""In-process trigger for ``run_alerts`` (hourly) and ``refresh_listings`` (every 10 minutes).

The web server process owns only the timer. Each run is a separate ``manage.py run_alerts``
child process, so a hung run can be killed (hard timeout) without touching request threads,
and the job lock still prevents overlap with manual runs or other server workers.
"""

from __future__ import annotations

import atexit
import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import connections

from Main.services.error_logging import persist_error
from Main.services.job_lock import JOB_ALREADY_RUNNING_EXIT_CODE

logger = logging.getLogger("server_logger")

STARTUP_DELAY_SECONDS = 120.0
HARD_TIMEOUT_GRACE_SECONDS = 300
SUMMARY_MAX_LENGTH = 200
LISTING_MAX_RUNTIME_SECONDS = 300
LISTING_TIMEOUT_GRACE_SECONDS = 120

ALERT_JOB, LISTING_JOB = "scheduled_alert_job", "scheduled_listing_refresh"
JOB_LOCATIONS = {ALERT_JOB: "run_alerts", LISTING_JOB: "refresh_listings"}
SUMMARY_PREFIXES = ("saved_searches_refreshed=", "listings_refreshed=")

SUCCEEDED, SKIPPED, FAILED, TIMED_OUT = "succeeded", "skipped", "failed", "timed_out"


@dataclass(frozen=True)
class SchedulerConfig:
    interval_seconds: int
    max_runtime_seconds: int
    listing_interval_seconds: int = 0  # 0 turns the page refresh off.

    def __post_init__(self) -> None:
        if self.interval_seconds <= 0 or self.max_runtime_seconds <= 0:
            raise ImproperlyConfigured("Alert scheduler interval and runtime must be positive")
        if self.listing_interval_seconds < 0:
            raise ImproperlyConfigured("Listing refresh interval must not be negative")

    @property
    def hard_timeout_seconds(self) -> int:
        # run_alerts stops cooperatively at max_runtime; the grace covers one in-flight unit.
        return self.max_runtime_seconds + HARD_TIMEOUT_GRACE_SECONDS


def alert_job_command(max_runtime_seconds: int) -> list[str]:
    manage = Path(settings.BASE_DIR) / "manage.py"
    return [
        sys.executable,
        str(manage),
        "run_alerts",
        "--max-runtime-seconds",
        str(max_runtime_seconds),
    ]


def listing_job_command() -> list[str]:
    return [
        sys.executable,
        str(Path(settings.BASE_DIR) / "manage.py"),
        "refresh_listings",
        "--max-runtime-seconds",
        str(LISTING_MAX_RUNTIME_SECONDS),
    ]


def _summary(output: str) -> str:
    lines = [line for line in output.splitlines() if line.startswith(SUMMARY_PREFIXES)]
    return lines[-1][:SUMMARY_MAX_LENGTH] if lines else "no summary"


def _report_failure(message: str, job: str) -> None:
    logger.error("%s", message)
    persist_error(error_code=job, message=message, location=JOB_LOCATIONS[job])


def run_alert_job(command: Sequence[str], *, timeout: float, job: str = ALERT_JOB) -> str:
    """Run one job to completion or kill it at ``timeout``; return the outcome label."""
    environment = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    process = subprocess.Popen(
        list(command),
        cwd=settings.BASE_DIR,
        env=environment,
        stdout=subprocess.PIPE,
        # stderr is inherited: per-search diagnostics appear on the server console as for a
        # manual run, and are not copied into persisted error logs.
        stderr=None,
        encoding="utf-8",
        errors="replace",
    )
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        _report_failure(f"{job} outcome={TIMED_OUT} timeout={timeout:g}s", job)
        return TIMED_OUT
    if process.returncode == 0:
        logger.info("%s outcome=%s %s", job, SUCCEEDED, _summary(output))
        return SUCCEEDED
    if process.returncode == JOB_ALREADY_RUNNING_EXIT_CODE:
        logger.info("%s outcome=%s reason=already_running", job, SKIPPED)
        return SKIPPED
    # Only the fixed-format summary is persisted, never free-form command output.
    _report_failure(f"{job} outcome={FAILED} exit={process.returncode} {_summary(output)}", job)
    return FAILED


class AlertScheduler:
    def __init__(
        self,
        config: SchedulerConfig,
        *,
        state_path: Path,
        run: Callable[..., str] = run_alert_job,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.config = config
        self.state_path = state_path
        self._run = run
        self._clock = clock
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        # Kept in memory too, so an unwritable state file cannot turn the loop into a busy retry.
        self._last_start: float | None = None
        self._last_listing_start: float | None = None

    def wait_seconds(self, *, first: bool) -> float:
        """Time until the next run, measured from the last recorded start across restarts."""
        try:
            recorded: float | None = float(self.state_path.read_text(encoding="ascii"))
        except (OSError, ValueError):
            recorded = None
        starts = [value for value in (recorded, self._last_start) if value is not None]
        last = max(starts) if starts else None
        interval = float(self.config.interval_seconds)
        remaining = 0.0 if last is None else last + interval - self._clock()
        # A start time in the future (clock moved back) never delays more than one interval.
        remaining = min(remaining, interval)
        return max(remaining, STARTUP_DELAY_SECONDS if first else 0.0)

    def run_once(self) -> str:
        # Record the start first so a crashed or killed run is not retried on every restart.
        self._last_start = self._clock()
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(f"{self._last_start:.0f}", encoding="ascii")
            return self._run(
                alert_job_command(self.config.max_runtime_seconds),
                timeout=self.config.hard_timeout_seconds,
            )
        except Exception as error:
            _report_failure(f"{ALERT_JOB} outcome=error type={type(error).__name__}", ALERT_JOB)
            return FAILED

    def listing_wait_seconds(self, *, first: bool) -> float:
        """Time until the next page refresh; in memory only, as each listing has its own due time."""
        interval = float(self.config.listing_interval_seconds)
        if not interval:
            return float("inf")
        if self._last_listing_start is None:
            return STARTUP_DELAY_SECONDS if first else 0.0
        return min(max(self._last_listing_start + interval - self._clock(), 0.0), interval)

    def run_listings_once(self) -> str:
        self._last_listing_start = self._clock()
        try:
            return self._run(
                listing_job_command(),
                timeout=LISTING_MAX_RUNTIME_SECONDS + LISTING_TIMEOUT_GRACE_SECONDS,
                job=LISTING_JOB,
            )
        except Exception as error:
            _report_failure(f"{LISTING_JOB} outcome=error type={type(error).__name__}", LISTING_JOB)
            return FAILED

    def _loop(self) -> None:
        first = True
        while True:
            # One thread runs both jobs in turn, so they never compete for the job lock.
            alert_wait = self.wait_seconds(first=first)
            listing_wait = self.listing_wait_seconds(first=first)
            if self._stop.wait(min(alert_wait, listing_wait)):
                return
            first = False
            try:
                if alert_wait <= listing_wait:
                    self.run_once()
                else:
                    self.run_listings_once()
            finally:
                # The scheduler thread's own connection (error logs) must not stay open idle.
                connections.close_all()

    def run_forever(self) -> None:
        """Run the loop in the calling thread until stop() (a dedicated scheduler process)."""
        logger.info(
            "alert_scheduler_running interval=%ss max_runtime=%ss",
            self.config.interval_seconds,
            self.config.max_runtime_seconds,
        )
        self._loop()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="alert-scheduler", daemon=True)
        self._thread.start()
        logger.info(
            "alert_scheduler_started interval=%ss max_runtime=%ss",
            self.config.interval_seconds,
            self.config.max_runtime_seconds,
        )

    def stop(self, timeout: float | None = None) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)


def configured_scheduler() -> AlertScheduler:
    """A scheduler built from settings, keeping its last-start time under .local."""
    config = SchedulerConfig(
        interval_seconds=settings.ALERT_SCHEDULER_INTERVAL_SECONDS,
        max_runtime_seconds=settings.ALERT_SCHEDULER_MAX_RUNTIME_SECONDS,
        listing_interval_seconds=settings.LISTING_REFRESH_INTERVAL_SECONDS,
    )
    return AlertScheduler(
        config, state_path=Path(settings.BASE_DIR) / ".local" / "alert-scheduler-last-start"
    )


_scheduler: AlertScheduler | None = None
_scheduler_lock = threading.Lock()


def start_alert_scheduler() -> AlertScheduler | None:
    """Start the process-wide scheduler once when ``SYSTEMA_ALERT_SCHEDULER`` is enabled."""
    global _scheduler
    if not settings.ALERT_SCHEDULER_ENABLED:
        return None
    with _scheduler_lock:
        if _scheduler is None:
            scheduler = configured_scheduler()
            scheduler.start()
            atexit.register(scheduler.stop, 1.0)
            _scheduler = scheduler
        return _scheduler
