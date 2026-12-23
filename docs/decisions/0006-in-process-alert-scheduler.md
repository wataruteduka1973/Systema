# ADR 0006: アプリ内常駐スケジューラーによる`run_alerts`定期実行

## Status

Accepted (2026-10-11). Supersedes decision 6 of `docs/plans/release-feature-roadmap.md` ("定期実行はデプロイ工程まで開始しない") for local use.

## Context

`run_alerts` already has a job lock, a cooperative time budget and nonzero failure exits
(`docs/features/release-readiness.md`). The deployment provider is not selected, but the user wants
saved searches and alerts refreshed hourly now. The user chose an in-app scheduler over the Windows
Task Scheduler or a hosting provider's cron. `docs/design/api.md` forbids running jobs inside API
requests, and release readiness requires a hard process timeout.

## Decision

- The web server process starts a daemon timer thread, `Main/services/alert_scheduler.py`. It is
  started from `System_Config/wsgi.py` and `asgi.py`, and only when `SYSTEMA_ALERT_SCHEDULER=true`.
  Management commands and tests never import these modules, so they never start it.
- Each run is a separate `manage.py run_alerts --max-runtime-seconds N` child process. The timer
  waits for it and kills it at `N + 300` seconds. Request threads never run a job.
- The default interval is 3600 seconds and is measured from the last recorded start
  (`.local/alert-scheduler-last-start`). A restart therefore does not trigger an extra run. Any
  first run waits 120 seconds after startup.
- `run_alerts` exits 75 when another job holds the lock. The scheduler logs that run as skipped.
  This covers several server workers or a concurrent manual run.
- Failures and timeouts go to the error log and `ErrorLog` (`scheduled_alert_job`). Only fixed
  labels and the command's summary line are recorded.

## Consequences

- No new dependency and no schema change. Runs happen only while the server is running.
- Each worker of a multi-worker server runs its own timer; the job lock keeps one job running and
  the others log `skipped`. A production deployment should enable the scheduler on one process
  only, or replace it with the provider's scheduler calling the same command.
- The 120-second startup delay and start-time file are per host. A container with an ephemeral
  filesystem runs once about 2 minutes after each deploy.

## Addendum (2026-10-13): per-search intervals

The timer still wakes hourly; it does not get a finer schedule. Instead each saved search has a
refresh interval of 1, 6 or 24 hours, and `run_alerts` skips searches that are not due, with a
10-minute tolerance for the timer's drift and a one-hour retry after a failed attempt. This keeps
one scheduler while reducing Yahoo requests for searches that need only a daily market view. See
`docs/features/alert-rules.md` (Refresh interval and status).

## Addendum (2026-11-08): dedicated scheduler process on Linux

For the Docker Compose deployment, `manage.py run_alert_scheduler` runs the same loop in the
foreground as a single `scheduler` service, and web workers keep the in-process timer disabled
(ADR 0007).

## Addendum (2026-12-23): listing page refresh between hourly runs

Hourly runs are too coarse to follow an auction's last hour. The same loop now also runs
`manage.py refresh_listings` every 10 minutes (`SYSTEMA_LISTING_REFRESH_INTERVAL_SECONDS`, 0 = off)
as its own child process with a 300-second budget. `run_alerts` keeps its hourly timer and goes
first when both are due. One thread runs both in turn and both take the same job lock, so a page
refresh never makes the hourly run skip. The refresh start time is kept in memory only, because
each listing stores its own last attempt. See `docs/features/listing-refresh.md`.

## Related Files

- `Main/services/alert_scheduler.py`, `Main/services/job_lock.py`
- `Main/management/commands/run_alerts.py`
- `System_Config/wsgi.py`, `System_Config/asgi.py`, `System_Config/settings.py`
- `run_systema.bat`
- `tests/unit/test_alert_scheduler.py`, `tests/integration/test_alert_job.py`
