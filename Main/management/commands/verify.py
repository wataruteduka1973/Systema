from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

FEATURE_TESTS = {
    "core-contracts": (
        "tests/integration/test_alert_command_usecase.py",
        "tests/integration/test_notifications.py",
        "tests/integration/test_search_persistence.py",
        "tests/integration/test_search_resend_contract.py",
        "tests/integration/test_external_search_api.py",
        "tests/integration/test_saved_searches.py",
        "tests/e2e/test_target_search_watch_browser.py",
        "tests/unit/test_market_search_usecase.py",
        "tests/unit/test_yahoo_marketplace.py",
        "tests/unit/test_profitability.py",
        "tests/unit/test_purchase_budget.py",
        "tests/e2e/test_core_contracts_browser.py",
    ),
    "admin-monitoring": (
        "tests/integration/test_admin_monitoring.py",
        "tests/integration/test_external_search_api.py",
        "tests/integration/test_auth.py",
        "tests/unit/test_external_search.py",
        "tests/unit/test_yahoo_parser.py",
        "tests/unit/test_logging_safety.py",
        "tests/e2e/test_admin_monitoring_browser.py",
    ),
    "error-logging": (
        "tests/unit/test_logging_safety.py",
        "tests/integration/test_error_logging.py",
    ),
    "listing-refresh": (
        "tests/unit/test_listing_refresh_schedule.py",
        "tests/unit/test_alert_scheduler.py",
        "tests/unit/test_seller_listing.py",
        "tests/integration/test_listing_refresh.py",
        "tests/integration/test_seller_listings.py",
        "tests/integration/test_notifications.py",
        "tests/integration/test_alert_rules.py",
        "tests/e2e/test_watchlist_cards_browser.py",
    ),
    "alerts": (
        "tests/integration/test_alert_command_usecase.py",
        "tests/integration/test_alert_job.py",
        "tests/unit/test_alert_scheduler.py",
        "tests/integration/test_alert_rules.py",
        "tests/integration/test_notifications.py",
        "tests/unit/test_database_config.py",
    ),
    "notifications": (
        "tests/integration/test_notifications.py",
        "tests/integration/test_saved_searches.py",
        "tests/unit/test_database_config.py",
    ),
    "seller-priority": (
        "tests/unit/test_seller_status.py",
        "tests/integration/test_seller_priority.py",
        "tests/integration/test_seller_listings.py",
    ),
    "seller-outcomes": (
        "tests/unit/test_profitability.py",
        "tests/unit/test_seller_status.py",
        "tests/integration/test_seller_priority.py",
        "tests/integration/test_seller_outcomes.py",
        "tests/integration/test_seller_outcome_analytics.py",
        "tests/e2e/test_seller_outcomes_browser.py",
        "tests/e2e/test_seller_sale_from_ended_browser.py",
        "tests/integration/test_seller_listings.py",
    ),
    "purchase-budget": (
        "tests/unit/test_purchase_budget.py",
        "tests/integration/test_purchase_budget.py",
        "tests/integration/test_inventory.py",
        "tests/integration/test_seller_listings.py",
        "tests/integration/test_api.py",
    ),
    "seller-status": (
        "tests/unit/test_seller_status.py",
        "tests/integration/test_seller_listings.py",
    ),
    "seller-management": (
        "tests/unit/test_seller_listing.py",
        "tests/unit/test_profitability.py",
        "tests/integration/test_seller_listings.py",
        "tests/integration/test_inventory.py",
    ),
    "market-search": (
        "tests/unit/test_yahoo_marketplace.py",
        "tests/unit/test_search_criteria.py",
        "tests/unit/test_search_observability.py",
        "tests/unit/test_market_statistics.py",
        "tests/integration/test_external_search_api.py",
        "tests/integration/test_market_search.py",
        "tests/integration/test_search_resend_contract.py",
    ),
    "recommendations": (
        "tests/unit/test_recommendations.py",
        "tests/unit/test_listing_images.py",
        "tests/unit/test_yahoo_parser.py",
        "tests/integration/test_top_page_recommendations.py",
        "tests/e2e/test_top_page_recommendations_browser.py",
        "tests/e2e/test_top_page_layout_browser.py",
    ),
    "ui-layout": (
        "tests/integration/test_page_layout.py",
        "tests/e2e/test_feedback_browser.py",
    ),
    "accounts": (
        "tests/integration/test_auth.py",
        "tests/integration/test_saved_searches.py",
    ),
    "prediction": (
        "tests/unit/test_time_series_analysis.py",
        "tests/unit/test_market_forecast.py",
        "tests/unit/test_yahoo_marketplace.py",
        "tests/e2e/test_market_analysis_browser.py",
        "tests/integration/test_api.py",
    ),
    "target-analysis": (
        "tests/unit/test_market_search_usecase.py",
        "tests/unit/test_buying_opportunity.py",
        "tests/unit/test_comparable_market.py",
        "tests/unit/test_market_statistics.py",
        "tests/unit/test_watchlist_analysis.py",
        "tests/integration/test_api.py",
        "tests/e2e/test_target_search_watch_browser.py",
        "tests/e2e/test_target_result_cards_browser.py",
        "tests/e2e/test_watchlist_cards_browser.py",
        "tests/integration/test_watchlist_images.py",
        "tests/integration/test_watchlist_decision.py",
    ),
    "inventory": (
        "tests/unit/test_profitability.py",
        "tests/integration/test_inventory.py",
    ),
    "release": (
        "tests/integration/test_release_gate.py",
        "tests/integration/test_alert_job.py",
        "tests/integration/test_alert_command_usecase.py",
        "tests/unit/test_alert_scheduler.py",
        "tests/unit/test_http_retry.py",
        "tests/unit/test_external_search.py",
        "tests/unit/test_seller_listing.py",
    ),
    "database": (
        "tests/unit/test_database_config.py",
        "tests/integration/test_database_command.py",
        "tests/integration/test_data_migration.py",
    ),
}

PATH_FEATURES = {
    "Main/services/admin_monitoring.py": "admin-monitoring",
    "Main/views/developer.py": "admin-monitoring",
    "Main/templates/base.html": "ui-layout",
    "Main/static/CSS/theme.css": "ui-layout",
    "Main/templates/StartMenu.html": "recommendations",
    "Main/templates/partials/recommendations.html": "recommendations",
    "Main/static/CSS/start-menu.css": "recommendations",
    "Main/static/JS/Recommendations.js": "recommendations",
    "Main/services/recommendations.py": "recommendations",
    "Main/domain/listing_image.py": "recommendations",
    "Main/templates/base_with_footer.html": "ui-layout",
    "Main/templates/header.html": "ui-layout",
    "Main/templates/footer.html": "ui-layout",
    "Main/static/JS/Feedback.js": "ui-layout",
    "Main/static/CSS/header.css": "ui-layout",
    "Main/static/CSS/footer.css": "ui-layout",
    "Main/static/CSS/feedback.css": "ui-layout",
    "Main/templates/developer/dashboard.html": "admin-monitoring",
    "Main/logging_filters.py": "error-logging",
    "Main/middleware/error_logging_middleware.py": "error-logging",
    "Main/services/error_logging.py": "error-logging",
    "Main/static/JS/ClientErrors.js": "error-logging",
    "Main/management/commands/prune_error_logs.py": "error-logging",
    "manage.py": "error-logging",
    "Main/models/alertrule.py": "alerts",
    "Main/services/alert_rules.py": "alerts",
    "Main/static/JS/AlertRules.js": "alerts",
    "Main/templates/alert_rules.html": "alerts",
    "Main/management/commands/run_alerts.py": "alerts",
    "Main/services/job_lock.py": "alerts",
    "Main/services/listing_refresh.py": "listing-refresh",
    "Main/domain/listing_refresh_schedule.py": "listing-refresh",
    "Main/management/commands/refresh_listings.py": "listing-refresh",
    "Main/services/alert_scheduler.py": "alerts",
    "System_Config/wsgi.py": "alerts",
    "System_Config/asgi.py": "alerts",
    "Main/infrastructure/http.py": "release",
    "Main/management/commands/check_release.py": "release",
    "Main/models/notification.py": "notifications",
    "Main/services/notifications.py": "notifications",
    "Main/static/JS/Notifications.js": "notifications",
    "Main/templates/notifications.html": "notifications",
    "Main/domain/purchase_budget.py": "purchase-budget",
    "Main/services/purchase_budget.py": "purchase-budget",
    "Main/models/purchasebudget.py": "purchase-budget",
    "Main/domain/seller_status.py": "seller-status",
    "Main/static/JS/PurchaseBudget.js": "purchase-budget",
    "Main/domain/seller_listing.py": "seller-management",
    "Main/models/sellerlisting.py": "seller-management",
    "Main/scraping/seller_listing.py": "seller-management",
    "Main/services/seller_listings.py": "seller-management",
    "Main/services/seller_outcomes.py": "seller-outcomes",
    "Main/static/JS/SellerOutcomes.js": "seller-outcomes",
    "Main/templates/seller_outcomes.html": "seller-outcomes",
    "Main/static/JS/SellerListings.js": "seller-management",
    "Main/services/search_criteria.py": "market-search",
    "Main/services/search_observability.py": "market-search",
    "Main/services/search_persistence.py": "market-search",
    "Main/services/marketplace.py": "market-search",
    "Main/infrastructure/marketplaces/yahoo.py": "market-search",
    "Main/views/api.py": "market-search",
    "Main/views/utils.py": "market-search",
    "Main/static/JS/MarketSearch.js": "market-search",
    "Main/templates/market_search.html": "market-search",
    "Main/views/accounts.py": "accounts",
    "Main/models/savedsearch.py": "accounts",
    "Main/services/saved_searches.py": "accounts",
    "Main/static/JS/SavedSearches.js": "accounts",
    "Main/templates/accounts/profile.html": "accounts",
    "Main/services/time_series_analysis.py": "prediction",
    "Main/services/market_forecast.py": "prediction",
    "Main/models/watchitem.py": "target-analysis",
    "Main/domain/market_listing.py": "target-analysis",
    "Main/services/market_search.py": "target-analysis",
    "Main/services/watchlist.py": "target-analysis",
    "Main/services/watchlist_analysis.py": "target-analysis",
    "Main/static/JS/Deep_Analysis_now.js": "target-analysis",
    "Main/templates/Deep_Analysis_now.html": "target-analysis",
    "Main/static/CSS/target-results.css": "target-analysis",
    "Main/domain/profitability.py": "inventory",
    "Main/models/inventoryitem.py": "inventory",
    "Main/services/inventory.py": "inventory",
    "Main/static/JS/InventoryManagement.js": "inventory",
    "Main/templates/seller_management.html": "seller-management",
}


def select_tests(changed_files: Sequence[str]) -> tuple[str, ...]:
    selected: set[str] = set()
    for raw_path in changed_files:
        path = raw_path.replace("\\", "/")
        if path.startswith("tests/") and path.endswith(".py"):
            selected.add(path)
        feature = PATH_FEATURES.get(path)
        if feature:
            selected.update(FEATURE_TESTS[feature])
        if path.startswith("Main/models/") or path.startswith("Main/migrations/"):
            selected.update(FEATURE_TESTS["database"])
    return tuple(sorted(selected))


def check_environment(environ: Mapping[str, str]) -> dict[str, str]:
    """Environment for check subprocesses, as CI runs them.

    manage.py sets DJANGO_SETTINGS_MODULE to the runtime settings, which would
    override pytest's configured test settings in the child process.
    """
    return {key: value for key, value in environ.items() if key != "DJANGO_SETTINGS_MODULE"}


def full_quality_commands(python: str) -> list[tuple[str, list[str]]]:
    """Repository-wide checks matching the CI "Lint and type check" job."""
    return [
        ("ruff", [python, "-m", "ruff", "check", "."]),
        ("format", [python, "-m", "black", "--check", "Main", "System_Config", "tests"]),
        ("mypy", [python, "-m", "mypy"]),
    ]


class Command(BaseCommand):
    help = "Run concise, scope-aware project verification."

    def add_arguments(self, parser):
        parser.add_argument("--basetemp", default=".verify-pytest-tmp")
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--feature", choices=sorted(FEATURE_TESTS))
        group.add_argument("--full", action="store_true")

    def handle(self, *args, **options):
        if options["full"]:
            tests = ("tests",)
            include_slow = True
            label = "full"
        elif options["feature"]:
            tests = FEATURE_TESTS[options["feature"]]
            include_slow = False
            label = f"feature:{options['feature']}"
        else:
            tests = select_tests(self._changed_files())
            include_slow = False
            label = "quick"

        python_files = self._changed_python_files()
        commands: list[tuple[str, list[str]]] = []
        if options["full"]:
            commands.extend(full_quality_commands(sys.executable))
        elif python_files:
            commands.append(("ruff", [sys.executable, "-m", "ruff", "check", *python_files]))
            commands.append(("format", [sys.executable, "-m", "black", "--check", *python_files]))
        if tests:
            pytest_command = [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--maxfail=1",
                "--disable-warnings",
                f"--basetemp={options['basetemp']}",
            ]
            if not include_slow:
                pytest_command.extend(("-m", "not slow"))
            pytest_command.extend(tests)
            commands.append(("pytest", pytest_command))
        commands.append(("django", [sys.executable, "manage.py", "check"]))
        if self._schema_changed():
            commands.append(
                (
                    "migrations",
                    [sys.executable, "manage.py", "makemigrations", "--check", "--dry-run"],
                )
            )

        self.stdout.write(f"verify {label}: {len(commands)} checks")
        for name, command in commands:
            self._run(name, command)
        self.stdout.write(self.style.SUCCESS(f"verify {label}: passed"))

    def _run(self, name: str, command: Sequence[str]) -> None:
        result = subprocess.run(
            command,
            cwd=Path.cwd(),
            env=check_environment(os.environ),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode == 0:
            self.stdout.write(self.style.SUCCESS(f"PASS {name}"))
            return

        details = (result.stdout + result.stderr).strip().splitlines()
        concise_details = "\n".join(details[-40:])
        raise CommandError(f"FAIL {name}\n{concise_details}")

    @staticmethod
    def _git_output(*args: str) -> tuple[str, ...]:
        result = subprocess.run(
            ("git", "-c", f"safe.directory={Path.cwd()}", *args),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0:
            raise CommandError("Git差分を取得できません。--featureまたは--fullを指定してください。")
        return tuple(line.strip() for line in result.stdout.splitlines() if line.strip())

    def _changed_files(self) -> tuple[str, ...]:
        tracked = self._git_output("diff", "--name-only", "HEAD")
        untracked = self._git_output("ls-files", "--others", "--exclude-standard")
        return tuple(dict.fromkeys((*tracked, *untracked)))

    def _changed_python_files(self) -> tuple[str, ...]:
        source_roots = ("Main/", "System_Config/", "tests/")
        return tuple(
            path
            for path in self._changed_files()
            if path.endswith(".py") and (path.startswith(source_roots) or path == "manage.py")
        )

    def _schema_changed(self) -> bool:
        return any(
            path.startswith("Main/models/") or path.startswith("Main/migrations/")
            for path in self._changed_files()
        )
