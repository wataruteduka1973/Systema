"""SQLiteからPostgreSQLへ移す所有権付きデータの選別と検証。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.sessions.models import Session
from django.core import serializers
from django.db.models import F, Model, Q, QuerySet

from Main.models.alertrule import AlertRule
from Main.models.auththrottle import AuthThrottle
from Main.models.errorlog import ErrorLog
from Main.models.inventoryitem import InventoryItem
from Main.models.notification import Notification
from Main.models.purchasebudget import CostSettings, PurchaseDecision
from Main.models.savedsearch import SavedSearch
from Main.models.scraping import scraping
from Main.models.searchrun import SearchRun
from Main.models.searchwordlog import searchwordlog
from Main.models.sellerlisting import SaleRecord, SellerListing, SellerListingSnapshot
from Main.models.watchitem import WatchItem, WatchPriceSnapshot

MIGRATION_FORMAT_VERSION = 2

OWNERLESS = Q(user__isnull=True, session_key="")
DUAL_OWNER = Q(user__isnull=False) & ~Q(session_key="")


@dataclass(frozen=True)
class MigrationTarget:
    """移行対象モデル。`excluded`は移行しない行を、件数の表示名ごとに重複なく分ける。"""

    label: str
    model: type[Model]
    excluded: tuple[tuple[str, Q], ...] = ()

    def selected(self) -> QuerySet[Any]:
        queryset = self.model._default_manager.order_by("pk")
        for _, condition in self.excluded:
            queryset = queryset.exclude(pk__in=self._matching(condition))
        return queryset

    def excluded_counts(self) -> dict[str, int]:
        return {label: self._matching(condition).count() for label, condition in self.excluded}

    def _matching(self, condition: Q) -> QuerySet[Any]:
        return self.model._default_manager.filter(condition).order_by().values("pk")


def _ownerless_parent(field: str) -> Q:
    return Q(
        **{
            f"{field}__isnull": False,
            f"{field}__user__isnull": True,
            f"{field}__session_key": "",
        }
    )


# 外部キーの参照先を先に置く。モデルを追加したら、ここか NOT_MIGRATED に必ず登録する。
MIGRATION_TARGETS = (
    MigrationTarget("groups", Group),
    MigrationTarget("users", get_user_model()),
    MigrationTarget("saved_searches", SavedSearch),
    MigrationTarget("search_runs", SearchRun, (("ownerless_search_runs", OWNERLESS),)),
    MigrationTarget(
        "items",
        scraping,
        (
            ("legacy_unlinked_items", Q(search_run__isnull=True)),
            ("ownerless_search_run_items", _ownerless_parent("search_run")),
        ),
    ),
    MigrationTarget("search_words", searchwordlog, (("ownerless_search_words", OWNERLESS),)),
    MigrationTarget("watch_items", WatchItem, (("ownerless_watch_items", OWNERLESS),)),
    MigrationTarget(
        "watch_price_snapshots",
        WatchPriceSnapshot,
        (("ownerless_watch_price_snapshots", _ownerless_parent("watch_item")),),
    ),
    MigrationTarget("cost_settings", CostSettings),
    MigrationTarget(
        "purchase_decisions",
        PurchaseDecision,
        (("ownerless_watch_purchase_decisions", _ownerless_parent("watch_item")),),
    ),
    MigrationTarget("inventory_items", InventoryItem),
    MigrationTarget("seller_listings", SellerListing),
    MigrationTarget("seller_listing_snapshots", SellerListingSnapshot),
    MigrationTarget("sale_records", SaleRecord),
    MigrationTarget(
        "alert_rules",
        AlertRule,
        (("ownerless_watch_alert_rules", _ownerless_parent("watch_item")),),
    ),
    MigrationTarget("notifications", Notification),
)

# 移行せず、件数だけを表示するモデル。
NOT_MIGRATED: tuple[tuple[str, type[Model]], ...] = (
    ("error_logs", ErrorLog),
    ("auth_throttles", AuthThrottle),
    ("sessions", Session),
    ("admin_log_entries", LogEntry),
)

# (件数の表示名, モデル, 参照先フィールド)。参照先は同じユーザーの所有でなければならない。
SAME_OWNER_LINKS: tuple[tuple[str, type[Model], str], ...] = (
    ("search_run_saved_searches", SearchRun, "saved_search"),
    ("inventory_watch_items", InventoryItem, "source_watch_item"),
    ("listing_inventory_items", SellerListing, "inventory_item"),
    ("sale_record_listings", SaleRecord, "seller_listing"),
    ("alert_rule_saved_searches", AlertRule, "saved_search"),
    ("alert_rule_watch_items", AlertRule, "watch_item"),
    ("alert_rule_listings", AlertRule, "seller_listing"),
)


def _inventory_with_ownerless_watch() -> QuerySet[InventoryItem]:
    return InventoryItem.objects.filter(_ownerless_parent("source_watch_item"))


def selected_objects() -> Iterator[Any]:
    """依存順に、通常移行へ含めるレコードだけを返す。"""
    unlinked = set(_inventory_with_ownerless_watch().values_list("pk", flat=True))
    for target in MIGRATION_TARGETS:
        for instance in target.selected().iterator():
            if isinstance(instance, InventoryItem) and instance.pk in unlinked:
                # 移行しないウォッチ商品への参照だけを外す（元の削除時の動作と同じSET_NULL）。
                instance.source_watch_item = None
            yield instance


def migration_counts() -> dict[str, int]:
    counts = {target.label: target.selected().count() for target in MIGRATION_TARGETS}
    return {**counts, "error_logs": 0}


def excluded_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    for target in MIGRATION_TARGETS:
        counts.update(target.excluded_counts())
    counts["unlinked_inventory_watch_items"] = _inventory_with_ownerless_watch().count()
    for label, model in NOT_MIGRATED:
        counts[label] = model._default_manager.count()
    return counts


def serialize_selected_data(output: Path) -> None:
    with output.open("w", encoding="utf-8", newline="\n") as stream:
        serializers.serialize(
            "json",
            selected_objects(),
            stream=stream,
            indent=2,
            use_natural_foreign_keys=True,
            use_natural_primary_keys=True,
        )


def write_manifest(
    output: Path,
    source_database: Path,
    source_hash: str,
    counts: dict[str, int],
    excluded: dict[str, int],
) -> Path:
    manifest_path = manifest_for(output)
    payload = {
        "format_version": MIGRATION_FORMAT_VERSION,
        "source_database": str(source_database),
        "source_sha256": source_hash,
        "fixture_sha256": sha256_file(output),
        "included": counts,
        "excluded": excluded,
    }
    manifest_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest_path


def load_manifest(fixture: Path) -> dict[str, Any]:
    manifest_path = manifest_for(fixture)
    if not manifest_path.is_file():
        raise ValueError(f"Manifest not found: {manifest_path}")
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    if payload.get("format_version") != MIGRATION_FORMAT_VERSION:
        raise ValueError(
            "Unsupported migration manifest version; export the SQLite data again "
            "with this version of Systema"
        )
    if payload.get("fixture_sha256") != sha256_file(fixture):
        raise ValueError("Migration fixture SHA256 does not match the manifest")
    return payload


def manifest_for(fixture: Path) -> Path:
    return fixture.with_suffix(fixture.suffix + ".manifest.json")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def target_counts() -> dict[str, int]:
    counts = {target.label: target.model._default_manager.count() for target in MIGRATION_TARGETS}
    return {**counts, "error_logs": ErrorLog.objects.count()}


def ownership_anomalies() -> dict[str, int]:
    invalid_owner = OWNERLESS | DUAL_OWNER
    anomalies = {
        "search_runs": SearchRun.objects.filter(invalid_owner).count(),
        "search_words": searchwordlog.objects.filter(invalid_owner).count(),
        "watch_items": WatchItem.objects.filter(invalid_owner).count(),
        "unlinked_items": scraping.objects.filter(search_run__isnull=True).count(),
    }
    for label, model, field in SAME_OWNER_LINKS:
        linked = model._default_manager.filter(**{f"{field}__isnull": False})
        same_owner = linked.filter(user=F(f"{field}__user"))
        anomalies[f"cross_owner_{label}"] = linked.count() - same_owner.count()
    return anomalies
