import json
import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management import CommandError, call_command
from django.core.management.color import no_style
from django.db import connection
from django.utils import timezone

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
from Main.services.data_migration import (
    MIGRATION_TARGETS,
    NOT_MIGRATED,
    excluded_counts,
    load_manifest,
    migration_counts,
    ownership_anomalies,
    serialize_selected_data,
    sha256_file,
    target_counts,
    write_manifest,
)

postgresql_only = pytest.mark.skipif(
    connection.vendor != "postgresql", reason="import command requires PostgreSQL"
)
sqlite_only = pytest.mark.skipif(
    connection.vendor != "sqlite", reason="export command requires SQLite"
)


def create_item(run, name="item"):
    return scraping.objects.create(
        search_run=run,
        SearchWord=name,
        SearchDay="2026-08-21",
        Bidding="1",
        EndPrice=1000,
        StartPrice=500,
        Name=name,
        URL=f"https://example.test/{name}",
    )


def create_full_dataset(username="full-user"):
    """移行対象の全モデルを1件以上、実際の参照関係で作る。"""
    now = timezone.now()
    user = get_user_model().objects.create_user(username=username)
    user.groups.add(Group.objects.create(name=f"{username}-group"))
    search = SavedSearch.objects.create(
        user=user, name="camera", keyword="camera", excluded_keywords=["junk"]
    )
    run = SearchRun.objects.create(user=user, saved_search=search, keyword="camera")
    create_item(run)
    searchwordlog.objects.create(user=user, word="camera")
    watch = WatchItem.objects.create(user=user, name="watch", url="https://example.test/watch")
    WatchPriceSnapshot.objects.create(watch_item=watch, price=1200)
    PurchaseDecision.objects.create(watch_item=watch, snapshot={"version": 1})
    CostSettings.objects.create(user=user, assumptions={"fee": 10})
    inventory = InventoryItem.objects.create(
        user=user, source_watch_item=watch, name="stock", acquisition_cost=1200
    )
    listing = SellerListing.objects.create(
        user=user,
        inventory_item=inventory,
        external_listing_id="x1",
        url="https://example.test/x1",
        name="listing",
        fee_rate=Decimal("0.08800"),
    )
    SellerListingSnapshot.objects.create(
        seller_listing=listing,
        current_price=2000,
        bidding=1,
        market_median=2100,
        predicted_sale_price=2200,
        observed_status="active",
        observed_at=now,
    )
    sale_values = {"user": user, "sale_price": 2000, "sold_at": now, "confirmed_profit": -50}
    SaleRecord.objects.create(seller_listing=listing, item_name="sold", **sale_values)
    SaleRecord.objects.create(item_name="listing deleted", **sale_values)
    rules = [
        AlertRule.objects.create(user=user, rule_type=rule_type, threshold_value=1, **target)
        for rule_type, target in (
            ("new_listing", {"saved_search": search}),
            ("price_below", {"watch_item": watch}),
            ("bid_stalled", {"seller_listing": listing}),
        )
    ]
    Notification.objects.create(
        user=user,
        event_type="alert_price_below",
        title="alert",
        message="message",
        source_type="alert_rule",
        source_id=rules[1].pk,
        dedupe_key=f"alert-rule:{rules[1].pk}:1",
    )
    return user


def domain_rows():
    """ユーザーの主キーは再採番されるため、ユーザー名に置き換えて全列を比較する。"""
    rows = {}
    for target in MIGRATION_TARGETS:
        if target.model._meta.app_label != "Main":
            continue
        values = list(target.model.objects.order_by("pk").values())
        for row in values:
            if row.get("user_id"):
                row["user_id"] = get_user_model().objects.get(pk=row["user_id"]).username
            for key, value in row.items():
                if hasattr(value, "microsecond"):  # fixtureの日時はミリ秒精度
                    row[key] = value.replace(microsecond=value.microsecond // 1000 * 1000)
        rows[target.label] = values
    return rows


def clear_targets():
    for target in reversed(MIGRATION_TARGETS):
        target.model.objects.all().delete()


def export_fixture(tmp_path):
    source = tmp_path / "db.sqlite3"
    source.write_bytes(b"sqlite")
    fixture = tmp_path / "migration.json"
    counts, excluded = migration_counts(), excluded_counts()
    serialize_selected_data(fixture)
    write_manifest(fixture, source, sha256_file(source), counts, excluded)
    return fixture


@pytest.mark.django_db
def test_migration_selection_excludes_unowned_legacy_data(tmp_path):
    user = get_user_model().objects.create_user(username="migration-user")
    user_run = SearchRun.objects.create(user=user, keyword="camera")
    session_run = SearchRun.objects.create(session_key="session-1", keyword="lens")
    SearchRun.objects.create(keyword="ownerless")

    for run in (user_run, session_run):
        scraping.objects.create(
            search_run=run,
            SearchWord=run.keyword,
            SearchDay="2026-08-21",
            Bidding="1",
            EndPrice=1000,
            StartPrice=500,
            Name=run.keyword,
            URL=f"https://example.test/{run.pk}",
        )
    scraping.objects.create(
        SearchWord="legacy",
        SearchDay="2020-01-01",
        Bidding="0",
        EndPrice=0,
        StartPrice=0,
        Name="legacy",
        URL="https://example.test/legacy",
    )
    searchwordlog.objects.create(user=user, word="camera")
    searchwordlog.objects.create(session_key="session-1", word="lens")
    searchwordlog.objects.create(word="ownerless")
    WatchItem.objects.create(user=user, name="camera", url="https://example.test/watch")
    ErrorLog.objects.create(error_code="legacy", error_message="legacy error")

    assert migration_counts() == {
        "groups": 0,
        "users": 1,
        "saved_searches": 0,
        "search_runs": 2,
        "items": 2,
        "search_words": 2,
        "watch_items": 1,
        "watch_price_snapshots": 0,
        "cost_settings": 0,
        "purchase_decisions": 0,
        "inventory_items": 0,
        "seller_listings": 0,
        "seller_listing_snapshots": 0,
        "sale_records": 0,
        "alert_rules": 0,
        "notifications": 0,
        "error_logs": 0,
    }
    assert excluded_counts() == {
        "ownerless_search_runs": 1,
        "legacy_unlinked_items": 1,
        "ownerless_search_run_items": 0,
        "ownerless_search_words": 1,
        "ownerless_watch_items": 0,
        "ownerless_watch_price_snapshots": 0,
        "ownerless_watch_purchase_decisions": 0,
        "ownerless_watch_alert_rules": 0,
        "unlinked_inventory_watch_items": 0,
        "error_logs": 1,
        "auth_throttles": 0,
        "sessions": 0,
        "admin_log_entries": 0,
    }

    fixture = tmp_path / "migration.json"
    serialize_selected_data(fixture)
    records = json.loads(fixture.read_text(encoding="utf-8"))
    models = [record["model"] for record in records]
    assert models.count("auth.user") == 1
    assert models.count("Main.searchrun") == 2
    assert models.count("Main.scraping") == 2
    assert "Main.errorlog" not in models


def test_manifest_detects_fixture_tampering(tmp_path):
    source = tmp_path / "db.sqlite3"
    fixture = tmp_path / "migration.json"
    source.write_bytes(b"sqlite")
    fixture.write_text("[]", encoding="utf-8")
    write_manifest(fixture, source, sha256_file(source), {}, {})

    assert load_manifest(fixture)["fixture_sha256"] == sha256_file(fixture)
    fixture.write_text("[ ]", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA256"):
        load_manifest(fixture)


@pytest.mark.django_db
def test_ownership_anomalies_detects_dual_and_missing_owners():
    user = get_user_model().objects.create_user(username="owner")
    SearchRun.objects.create(user=user, session_key="unexpected", keyword="dual")
    SearchRun.objects.create(keyword="missing")

    assert ownership_anomalies()["search_runs"] == 2


def test_every_model_is_migrated_or_reported_as_excluded():
    """モデル追加時に、移行からも除外件数からも漏れることを防ぐ。"""
    registered = {target.model for target in MIGRATION_TARGETS}
    registered |= {model for _, model in NOT_MIGRATED}
    recreated_by_migrate = {ContentType, Permission}

    assert set(apps.get_models()) - registered == recreated_by_migrate


def test_targets_follow_dependency_order():
    position = {target.model: index for index, target in enumerate(MIGRATION_TARGETS)}
    for model, index in position.items():
        for field in model._meta.get_fields():
            if field.concrete and field.is_relation and field.related_model in position:
                assert position[field.related_model] < index, f"{model.__name__}.{field.name}"


@pytest.mark.django_db
def test_round_trip_keeps_every_owned_model(tmp_path):
    create_full_dataset()
    before = domain_rows()
    expected = migration_counts()
    assert all(count for label, count in expected.items() if label != "error_logs")
    fixture = export_fixture(tmp_path)

    clear_targets()
    assert not any(target_counts().values())
    call_command("loaddata", str(fixture), verbosity=0)

    assert target_counts() == expected
    assert domain_rows() == before
    assert get_user_model().objects.get().groups.get().name == "full-user-group"
    assert not any(ownership_anomalies().values())


@pytest.mark.django_db
def test_children_of_ownerless_records_are_excluded_and_counted(tmp_path):
    user = get_user_model().objects.create_user(username="owner")
    create_item(SearchRun.objects.create(keyword="ownerless"))
    watch = WatchItem.objects.create(name="ownerless", url="https://example.test/ownerless")
    WatchPriceSnapshot.objects.create(watch_item=watch, price=1)
    PurchaseDecision.objects.create(watch_item=watch)
    AlertRule.objects.create(
        user=user, watch_item=watch, rule_type="price_below", threshold_value=1
    )
    inventory = InventoryItem.objects.create(user=user, source_watch_item=watch, name="stock")
    AuthThrottle.objects.create(
        action="login", identity_hash="hash", window_started_at=timezone.now()
    )

    nonzero = {label: count for label, count in excluded_counts().items() if count}
    assert nonzero == {
        "ownerless_search_runs": 1,
        "ownerless_search_run_items": 1,
        "ownerless_watch_items": 1,
        "ownerless_watch_price_snapshots": 1,
        "ownerless_watch_purchase_decisions": 1,
        "ownerless_watch_alert_rules": 1,
        "unlinked_inventory_watch_items": 1,
        "auth_throttles": 1,
    }
    for target in MIGRATION_TARGETS:
        total = target.selected().count() + sum(target.excluded_counts().values())
        assert total == target.model.objects.count(), target.label

    expected = migration_counts()
    fixture = export_fixture(tmp_path)
    inventory.refresh_from_db()
    assert inventory.source_watch_item_id == watch.pk  # 移行元は変更しない

    clear_targets()
    call_command("loaddata", str(fixture), verbosity=0)
    assert target_counts() == expected
    assert InventoryItem.objects.get().source_watch_item_id is None


@pytest.mark.django_db
def test_ownership_anomalies_detects_links_to_another_owner():
    create_full_dataset("first")
    other = get_user_model().objects.create_user(username="other")
    assert not any(ownership_anomalies().values())

    # 販売実績は出品がないものを1件含むため、出品ありの1件だけが検出される。
    for model in (SearchRun, InventoryItem, SaleRecord, AlertRule):
        model.objects.update(user=other)

    assert {label: count for label, count in ownership_anomalies().items() if count} == {
        "cross_owner_search_run_saved_searches": 1,
        "cross_owner_inventory_watch_items": 1,
        "cross_owner_listing_inventory_items": 1,
        "cross_owner_sale_record_listings": 1,
        "cross_owner_alert_rule_saved_searches": 1,
        "cross_owner_alert_rule_watch_items": 1,
        "cross_owner_alert_rule_listings": 1,
    }


def test_manifest_rejects_previous_format(tmp_path):
    fixture = tmp_path / "migration.json"
    fixture.write_text("[]", encoding="utf-8")
    source = tmp_path / "db.sqlite3"
    source.write_bytes(b"sqlite")
    manifest = write_manifest(fixture, source, sha256_file(source), {}, {})
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    manifest.write_text(json.dumps({**payload, "format_version": 1}), encoding="utf-8")

    with pytest.raises(ValueError, match="export the SQLite data again"):
        load_manifest(fixture)


@sqlite_only
@pytest.mark.django_db(transaction=True)
def test_export_command_prints_included_and_excluded_counts(tmp_path, capsys):
    create_full_dataset()
    ErrorLog.objects.create(error_code="legacy", error_message="legacy error")
    source = Path(str(connection.settings_dict["NAME"]))
    backup = tmp_path / "backup.sqlite3"
    shutil.copyfile(source, backup)
    fixture = tmp_path / "migration.json"

    call_command("export_postgresql_data", output=str(fixture), sqlite_backup=str(backup))

    output = capsys.readouterr().out
    assert f"included: {migration_counts()}" in output
    assert f"excluded: {excluded_counts()}" in output
    assert load_manifest(fixture)["excluded"]["error_logs"] == 1


@postgresql_only
@pytest.mark.django_db
def test_import_command_loads_data_and_resets_sequences(tmp_path, capsys):
    create_full_dataset()
    before = domain_rows()
    expected = migration_counts()
    fixture = export_fixture(tmp_path)
    clear_targets()
    connection.check_constraints()
    tables = [target.model._meta.db_table for target in MIGRATION_TARGETS]
    with connection.cursor() as cursor:
        for statement in connection.ops.sql_flush(
            no_style(), tables, reset_sequences=True, allow_cascade=True
        ):
            cursor.execute(statement)

    call_command("import_postgresql_data", str(fixture))

    output = capsys.readouterr().out
    assert f"imported: {expected}" in output
    assert "not migrated: {" in output
    assert domain_rows() == before
    # シーケンスが最大IDへ調整されていれば、新しい行は必ず投入済みの行より後ろの主キーになる。
    models = [target.model for target in MIGRATION_TARGETS]
    imported = {model: set(model.objects.values_list("pk", flat=True)) for model in models}
    create_full_dataset("after-import")
    for model, pks in imported.items():
        created = set(model.objects.values_list("pk", flat=True)) - pks
        assert min(created) == max(pks) + 1, model.__name__


@postgresql_only
@pytest.mark.django_db
def test_import_command_rolls_back_cross_owner_links(tmp_path):
    create_full_dataset()
    other = get_user_model().objects.create_user(username="other")
    SaleRecord.objects.update(user=other)
    fixture = export_fixture(tmp_path)
    clear_targets()

    with pytest.raises(CommandError, match="cross_owner_sale_record_listings': 1"):
        call_command("import_postgresql_data", str(fixture))

    assert not any(target_counts().values())
