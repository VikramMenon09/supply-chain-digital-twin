"""Shared fixtures: tiny hand-built models, the real WIOD model, and an API client that
runs against a temporary copy of the database (the live data/app.db is never opened for writing)."""
from __future__ import annotations

import shutil
import sqlite3
import socket
from pathlib import Path

import numpy as np
import pytest

from backend import db, ingest
from backend.model import IOModel

ROOT = Path(__file__).resolve().parent.parent
REAL_NPZ = ROOT / "data" / "processed" / "wiod2014.npz"
REAL_DB = ROOT / "data" / "app.db"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


# ----------------------------------------------------------------------------- tiny models
def build_2x1() -> IOModel:
    """2 economies x 1 sector with round numbers (worked by hand in test_model_hand.py).

    Z (supplier row, buyer column) = [[20, 40], [10, 60]]
    F (supplier row, destination economy column) = [[30, 10], [20, 110]]
    x = [100, 200]; va = x - column sums of Z = [70, 100]
    """
    Z = [[20, 40], [10, 60]]
    F = [[30, 10], [20, 110]]
    x = [100, 200]
    va = [70, 100]
    return IOModel(Z, F, x, va, ["AAA", "BBB"], ["C1"])


def build_2x2() -> IOModel:
    """2 economies x 2 sectors (C1 goods, J1 service), x = 100 everywhere.

    Row/column order: AAA.C1, AAA.J1, BBB.C1, BBB.J1.
    """
    Z = [[10, 20, 10, 0],
         [0, 10, 0, 10],
         [10, 0, 20, 10],
         [0, 10, 0, 10]]
    F = [[40, 20], [60, 20], [20, 40], [30, 50]]
    x = [100, 100, 100, 100]
    va = [80, 60, 70, 70]
    return IOModel(Z, F, x, va, ["AAA", "BBB"], ["C1", "J1"])


def build_random_3x2(seed: int = 7) -> IOModel:
    """3 economies x 2 sectors with random but consistent flows (x = row sums of Z plus final demand)."""
    rng = np.random.default_rng(seed)
    C, S = 3, 2
    n = C * S
    Z = rng.uniform(1, 30, size=(n, n))
    F = rng.uniform(20, 80, size=(n, C))
    x = Z.sum(axis=1) + F.sum(axis=1)
    va = x - Z.sum(axis=0)
    assert (va > 0).all()  # productive economy
    return IOModel(Z, F, x, va, ["AAA", "BBB", "CCC"], ["C1", "J1"])


@pytest.fixture(scope="session")
def m2x1() -> IOModel:
    return build_2x1()


@pytest.fixture(scope="session")
def m2x2() -> IOModel:
    return build_2x2()


@pytest.fixture(scope="session")
def m3x2() -> IOModel:
    return build_random_3x2()


# ----------------------------------------------------------------------------- real model
@pytest.fixture(scope="session")
def real_arrays() -> dict:
    if not REAL_NPZ.is_file():
        pytest.skip(f"real WIOD table not present at {REAL_NPZ}")
    return ingest.load_processed(REAL_NPZ)


@pytest.fixture(scope="session")
def real_model(real_arrays) -> IOModel:
    d = real_arrays
    return IOModel(d["Z"], d["F"], d["x"], d["va"], list(d["countries"]), list(d["sectors"]))


@pytest.fixture(params=[
    "m2x1", "m2x2", "m3x2",
    pytest.param("real_model", marks=pytest.mark.real),
])
def any_model(request) -> IOModel:
    """Every model the invariants must hold on: three synthetic ones and the real table."""
    return request.getfixturevalue(request.param)


# ----------------------------------------------------------------------------- API client
@pytest.fixture(scope="session")
def api_paths(tmp_path_factory):
    """A temporary copy of the database (plus any WAL/SHM side files), so the live app.db is only read."""
    if not REAL_NPZ.is_file() or not REAL_DB.is_file():
        pytest.skip("real data (wiod2014.npz and app.db) not present")
    tmp = tmp_path_factory.mktemp("api")
    dst = tmp / "app.db"
    for suffix in ("", "-wal", "-shm"):
        src = Path(str(REAL_DB) + suffix)
        if src.is_file():
            shutil.copy2(src, Path(str(dst) + suffix))
    return {"db": dst, "logs": tmp / "logs"}


@pytest.fixture(scope="session")
def _api_app(api_paths):
    """Start the real FastAPI app (real lifespan, real model) pointed at the temporary DB."""
    from fastapi.testclient import TestClient
    from backend import app as app_module

    mp = pytest.MonkeyPatch()
    mp.setattr(db, "DB_PATH", api_paths["db"])
    mp.setattr(db, "LOG_DIR", api_paths["logs"])
    try:
        with TestClient(app_module.app) as client:
            yield client, app_module
    finally:
        mp.undo()


@pytest.fixture
def api(_api_app, api_paths):
    """Per-test client with a clean limiter, no scenarios and default settings."""
    client, app_module = _api_app

    def clean():
        app_module.rate_limit.hits.clear()
        con = sqlite3.connect(api_paths["db"])
        try:
            with con:
                con.execute("DELETE FROM scenarios")
                con.execute("DELETE FROM settings")
        finally:
            con.close()

    clean()
    yield client
    clean()


@pytest.fixture
def app_module(_api_app):
    return _api_app[1]


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """An empty migrated database at a temporary path."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    conn = db.connect()
    db.migrate(conn)
    yield conn
    conn.close()


# ----------------------------------------------------------------------------- network
def _online(host: str, port: int = 443, timeout: float = 4.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


@pytest.fixture(scope="session")
def wits_online():
    if not _online("wits.worldbank.org"):
        pytest.skip("offline: wits.worldbank.org unreachable")


@pytest.fixture(scope="session")
def portwatch_online():
    if not _online("services9.arcgis.com"):
        pytest.skip("offline: services9.arcgis.com unreachable")
