"""SQLite schema, migrations and settings storage (always on a temporary database)."""
from __future__ import annotations

import sqlite3

import pytest

from backend import db


def tables(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_migrate_creates_every_table_and_records_the_version(temp_db):
    assert {"settings", "scenarios", "layers", "ports", "countries", "wits_log", "wits_flows", "wits_totals",
            "wits_products", "wits_partners", "schema_version"} <= tables(temp_db)
    assert temp_db.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == db.SCHEMA_VERSION == 2


def test_migrate_is_idempotent(temp_db):
    assert db.migrate(temp_db) == db.SCHEMA_VERSION
    assert temp_db.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == len(db.MIGRATIONS)


def test_a_failing_migration_rolls_back_and_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "x.db")
    monkeypatch.setattr(db, "MIGRATIONS", [(1, ["CREATE TABLE a (id INTEGER)", "CREATE TABLE a (id INTEGER)"])])
    conn = db.connect()
    with pytest.raises(sqlite3.OperationalError):
        db.migrate(conn)
    assert "a" not in tables(conn)
    assert conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == 0
    conn.close()


def test_settings_default_then_override_roundtrip(temp_db):
    assert db.get_settings(temp_db) == db.DEFAULT_SETTINGS
    db.put_settings(temp_db, {"phi_central": 0.4, "maritime_share": 0.5})
    got = db.get_settings(temp_db)
    assert got["phi_central"] == 0.4 and got["maritime_share"] == 0.5 and got["phi_low"] == 0.25
    db.put_settings(temp_db, {"phi_central": 0.45})
    assert db.get_settings(temp_db)["phi_central"] == 0.45


def test_unknown_stored_setting_keys_are_ignored(temp_db):
    with temp_db:
        temp_db.execute("INSERT INTO settings VALUES ('evil', '1')")
    assert "evil" not in db.get_settings(temp_db)


def test_layer_upsert_and_lookup(temp_db):
    assert db.get_layer(temp_db, "ports") is None
    db.set_layer(temp_db, "ports", "unavailable", "down", None, 0)
    db.set_layer(temp_db, "ports", "ok", None, "2026-01-01T00:00:00Z", 12)
    assert db.get_layer(temp_db, "ports") == {"name": "ports", "status": "ok", "reason": None,
                                              "retrieved": "2026-01-01T00:00:00Z", "count": 12}


def test_connect_uses_wal_and_row_factory(temp_db):
    assert temp_db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert temp_db.execute("SELECT 1 AS one").fetchone()["one"] == 1


def test_load_env_never_overrides_existing_variables(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# comment\nSC_TEST_A=from_file\nSC_TEST_B = \"quoted\"\nnot a pair\n\n")
    monkeypatch.setenv("SC_TEST_A", "already")
    monkeypatch.delenv("SC_TEST_B", raising=False)
    db.load_env(env)
    import os
    assert os.environ["SC_TEST_A"] == "already"
    assert os.environ["SC_TEST_B"] == "quoted"
    monkeypatch.delenv("SC_TEST_B")
