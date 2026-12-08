"""Paths, .env loading, and the SQLite schema with a schema_version migration step."""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
LOG_DIR = ROOT / "logs"
DB_PATH = DATA_DIR / "app.db"
WIOD_RAW = RAW_DIR / "WIOT2014_October16_ROW.RData"
WIOD_NPZ = PROCESSED_DIR / "wiod2014.npz"


def load_env(path: Path | None = None) -> None:
    """Minimal .env loader (KEY=VALUE lines). Never overrides variables already set."""
    p = path or (ROOT / ".env")
    if not p.is_file():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()

DEFAULT_SETTINGS = {
    "phi_low": 0.25,
    "phi_central": 0.5,
    "phi_high": 1.0,
    "maritime_share": 0.8,
}

# Each migration: (version, [sql statements]). Append only; never edit an applied one.
MIGRATIONS: list[tuple[int, list[str]]] = [
    (1, [
        "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
        """CREATE TABLE scenarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            type TEXT NOT NULL,
            params TEXT NOT NULL,
            result TEXT NOT NULL,
            created_at TEXT NOT NULL)""",
        """CREATE TABLE layers (
            name TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            reason TEXT,
            retrieved TEXT,
            count INTEGER)""",
        """CREATE TABLE ports (
            id TEXT PRIMARY KEY,
            name TEXT, iso3 TEXT, country TEXT, lat REAL, lon REAL,
            share_import REAL, share_export REAL, vessel_count INTEGER,
            locode TEXT, retrieved TEXT)""",
        "CREATE INDEX idx_ports_iso3 ON ports(iso3)",
        """CREATE TABLE countries (
            iso3 TEXT PRIMARY KEY,
            name TEXT, region TEXT, capital TEXT, lat REAL, lon REAL,
            is_aggregate INTEGER NOT NULL DEFAULT 0, source TEXT, retrieved TEXT)""",
    ]),
    (2, [
        """CREATE TABLE wits_log (
            reporter TEXT NOT NULL, year INTEGER NOT NULL,
            status TEXT NOT NULL, n_rows INTEGER, error TEXT,
            wits_code TEXT, world_total_musd REAL, fetched_at TEXT,
            PRIMARY KEY (reporter, year))""",
        """CREATE TABLE wits_flows (
            reporter TEXT NOT NULL, year INTEGER NOT NULL,
            partner TEXT NOT NULL, product TEXT NOT NULL,
            value_musd REAL NOT NULL,
            PRIMARY KEY (reporter, year, partner, product)) WITHOUT ROWID""",
        """CREATE TABLE wits_totals (
            reporter TEXT NOT NULL, year INTEGER NOT NULL,
            partner TEXT NOT NULL, value_musd REAL NOT NULL,
            PRIMARY KEY (reporter, year, partner)) WITHOUT ROWID""",
        "CREATE TABLE wits_products (id TEXT PRIMARY KEY, name TEXT)",
        "CREATE TABLE wits_partners (iso3 TEXT PRIMARY KEY, name TEXT)",
    ]),
]
SCHEMA_VERSION = MIGRATIONS[-1][0]


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def migrate(conn: sqlite3.Connection) -> int:
    """Apply pending migrations in order, each in its own transaction. Returns the version."""
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
    conn.commit()
    cur = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_version").fetchone()[0]
    for version, stmts in MIGRATIONS:
        if version <= cur:
            continue
        try:
            conn.execute("BEGIN")
            for s in stmts:
                conn.execute(s)
            conn.execute("INSERT INTO schema_version(version, applied_at) VALUES (?, datetime('now'))", (version,))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        cur = version
    return cur


def get_settings(conn: sqlite3.Connection) -> dict:
    out = dict(DEFAULT_SETTINGS)
    for r in conn.execute("SELECT key, value FROM settings"):
        if r["key"] in out:
            out[r["key"]] = json.loads(r["value"])
    return out


def put_settings(conn: sqlite3.Connection, s: dict) -> None:
    with conn:
        for k, v in s.items():
            conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                         "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (k, json.dumps(v)))


def set_layer(conn: sqlite3.Connection, name: str, status: str, reason: str | None,
              retrieved: str | None, count: int | None) -> None:
    with conn:
        conn.execute(
            "INSERT INTO layers(name, status, reason, retrieved, count) VALUES (?,?,?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET status=excluded.status, reason=excluded.reason, "
            "retrieved=excluded.retrieved, count=excluded.count",
            (name, status, reason, retrieved, count))


def get_layer(conn: sqlite3.Connection, name: str) -> dict | None:
    r = conn.execute("SELECT * FROM layers WHERE name = ?", (name,)).fetchone()
    return dict(r) if r else None
