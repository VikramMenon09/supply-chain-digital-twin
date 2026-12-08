"""Data ingestion: WIOD (RData -> npz), PortWatch, World Bank countries, WITS (background)."""
from __future__ import annotations

import os
import sys
import threading
import time
import warnings
import zlib
from datetime import datetime, timezone
from pathlib import Path

import httpx
import numpy as np

from . import db

WIOD_URL = "https://dataverse.nl/api/access/datafile/199101"
WIOD_HEADER_OFFSET = 555917574      # local file header of the 2014 member inside the 642 MB zip
WIOD_COMPRESSED_SIZE = 42917407

PORTS_URL = ("https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
             "PortWatch_ports_database/FeatureServer/0/query")
WB_URL = "https://api.worldbank.org/v2/country"
WITS_URL = ("https://wits.worldbank.org/API/V1/SDMX/V21/datasource/tradestats-trade/reporter/{rep}"
            "/year/{year}/partner/all/product/all/indicator/XPRT-TRD-VL?format=JSON")

# WITS partner codes that are regional groups or non-countries (verified from a real response).
WITS_AGGREGATES = {"WLD", "EAS", "ECS", "LCN", "MEA", "NAC", "OAS", "SAS", "SSF", "UNS", "BUN"}
# WITS legacy codes that denote a country (names checked in a real response: Romania, Congo Dem. Rep.,
# East Timor, Serbia).
WITS_ALIASES = {"ROM": "ROU", "ZAR": "COD", "TMP": "TLS", "SER": "SRB"}
# Our ISO3 -> the code WITS uses as a reporter.
WITS_REPORTER_CODE = {"ROU": "ROM"}

UA = "supply-chain-twin/1.0 (local research app)"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _client(timeout: float = 60.0) -> httpx.Client:
    return httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": UA})


# --------------------------------------------------------------------- WIOD
def download_wiod_member(dest: Path, log=print) -> None:
    """Fetch only the 2014 table member of the WIOD zip by HTTP byte range and inflate it."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    with _client(300) as c:
        r = c.get(WIOD_URL, headers={"Range": f"bytes={WIOD_HEADER_OFFSET}-{WIOD_HEADER_OFFSET + 29}"})
        if r.status_code != 206 or len(r.content) != 30 or r.content[:4] != b"PK\x03\x04":
            raise RuntimeError(f"unexpected local-header response: HTTP {r.status_code}, {len(r.content)} bytes")
        name_len = int.from_bytes(r.content[26:28], "little")
        extra_len = int.from_bytes(r.content[28:30], "little")
        start = WIOD_HEADER_OFFSET + 30 + name_len + extra_len
        end = start + WIOD_COMPRESSED_SIZE - 1
        log(f"[wiod] downloading bytes {start}-{end} ({WIOD_COMPRESSED_SIZE / 1e6:.1f} MB)")
        dec = zlib.decompressobj(-15)
        got = 0
        with c.stream("GET", WIOD_URL, headers={"Range": f"bytes={start}-{end}"}) as resp:
            if resp.status_code != 206:
                raise RuntimeError(f"range request failed: HTTP {resp.status_code}")
            with open(tmp, "wb") as fh:
                for chunk in resp.iter_bytes(1 << 20):
                    got += len(chunk)
                    fh.write(dec.decompress(chunk))
                fh.write(dec.flush())
    if got != WIOD_COMPRESSED_SIZE:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"short download: {got} of {WIOD_COMPRESSED_SIZE} bytes")
    os.replace(tmp, dest)


def convert_wiod(raw: Path, out: Path, log=print) -> None:
    import rdata
    warnings.filterwarnings("ignore", message="Missing constructor")
    t0 = time.time()
    df = rdata.read_rda(str(raw))["wiot"]
    codes = df["IndustryCode"].astype(str).to_numpy()
    ctry = df["Country"].astype(str).to_numpy()
    cols = [str(c) for c in df.columns]
    n = 2464
    ic = df["IndustryCode"].astype(str).to_numpy()
    first_sector = ic[:56]
    countries = list(dict.fromkeys(ctry[:n]))
    if len(countries) != 44 or any(not (ic[i * 56:(i + 1) * 56] == first_sector).all() for i in range(44)):
        raise RuntimeError("unexpected WIOD layout: not 44 economies x 56 identical sectors")
    desc = df["IndustryDescription"].astype(str).to_numpy()[:56]
    Z = df.iloc[:n, 5:5 + n].to_numpy(dtype=np.float64)
    F = df.iloc[:n, 5 + n:5 + n + 220].to_numpy(dtype=np.float64).reshape(n, 44, 5).sum(axis=2)
    go = df.index[df["IndustryCode"].astype(str) == "GO"]
    vr = df.index[df["IndustryCode"].astype(str) == "VA"]
    if len(go) != 1 or len(vr) != 1:
        raise RuntimeError("GO or VA row not found")
    x = df.loc[go[0]].iloc[5:5 + n].to_numpy(dtype=np.float64)
    va = df.loc[vr[0]].iloc[5:5 + n].to_numpy(dtype=np.float64)
    expect = [f"{c}{k}" for c in countries for k in range(1, 57)]
    if cols[5:5 + n] != expect:
        raise RuntimeError("intermediate columns are not in country-then-sector order")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part.npz")
    np.savez(tmp, Z=Z.astype(np.float32), F=F.astype(np.float32), x=x, va=va,
             countries=np.array([str(c) for c in countries], dtype=str),
             sectors=np.array([str(c) for c in first_sector], dtype=str),
             sector_names=np.array([str(c) for c in desc], dtype=str), year=np.array(2014))
    os.replace(tmp, out)
    log(f"[wiod] converted {raw.name} -> {out.name} in {time.time() - t0:.1f}s "
        f"({out.stat().st_size / 1e6:.1f} MB)")


def ensure_wiod(log=print) -> Path:
    if db.WIOD_NPZ.is_file():
        log(f"[wiod] present: {db.WIOD_NPZ.name}")
        return db.WIOD_NPZ
    if not db.WIOD_RAW.is_file():
        log("[wiod] raw RData missing, downloading one zip member by byte range")
        download_wiod_member(db.WIOD_RAW, log)
    convert_wiod(db.WIOD_RAW, db.WIOD_NPZ, log)
    return db.WIOD_NPZ


def load_processed(path: Path | None = None) -> dict:
    z = np.load(path or db.WIOD_NPZ, allow_pickle=False)
    return {k: z[k] for k in z.files}


# ----------------------------------------------------------------- PortWatch
def fetch_ports(conn, log=print, max_age_days: float = 7.0, force: bool = False) -> None:
    layer = db.get_layer(conn, "ports")
    if layer and layer["status"] == "ok" and not force and layer["retrieved"]:
        age = (datetime.now(timezone.utc) - datetime.strptime(layer["retrieved"], "%Y-%m-%dT%H:%M:%SZ")
               .replace(tzinfo=timezone.utc)).total_seconds() / 86400
        if age < max_age_days:
            log(f"[ports] fresh ({layer['count']} ports, retrieved {layer['retrieved']}), skipping")
            return
    try:
        feats, offset = [], 0
        with _client() as c:
            while True:
                r = c.get(PORTS_URL, params={"where": "1=1", "outFields": "*", "returnGeometry": "false",
                                             "f": "json", "resultOffset": offset, "resultRecordCount": 1000})
                r.raise_for_status()
                j = r.json()
                if "error" in j:
                    raise RuntimeError(f"ArcGIS error: {j['error']}")
                page = j.get("features", [])
                feats.extend(page)
                offset += len(page)
                if not page or not j.get("exceededTransferLimit"):
                    break
        if not feats:
            raise RuntimeError("PortWatch returned zero ports")
        ts = now_iso()
        rows = []
        for f in feats:
            a = f["attributes"]
            if a.get("lat") is None or a.get("lon") is None or not a.get("portid"):
                continue
            rows.append((a["portid"], a.get("portname"), a.get("ISO3"), a.get("country"), a["lat"], a["lon"],
                         a.get("share_country_maritime_import"), a.get("share_country_maritime_export"),
                         a.get("vessel_count_total"), a.get("LOCODE"), ts))
        with conn:
            conn.execute("DELETE FROM ports")
            conn.executemany("INSERT INTO ports VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        db.set_layer(conn, "ports", "ok", None, ts, len(rows))
        log(f"[ports] stored {len(rows)} ports")
    except Exception as e:  # never fatal: the app reports the layer as unavailable
        reason = f"{type(e).__name__}: {e}"
        have = conn.execute("SELECT COUNT(*) FROM ports").fetchone()[0]
        if have:
            prev = db.get_layer(conn, "ports") or {}
            db.set_layer(conn, "ports", "ok", f"refresh failed, using stored copy: {reason}",
                         prev.get("retrieved"), have)
        else:
            db.set_layer(conn, "ports", "unavailable", reason, None, 0)
        log(f"[ports] FAILED: {reason}")


# ------------------------------------------------------------- World Bank
def fetch_countries(conn, log=print, max_age_days: float = 30.0, force: bool = False) -> None:
    layer = db.get_layer(conn, "countries")
    if layer and layer["status"] == "ok" and not force and layer["retrieved"]:
        age = (datetime.now(timezone.utc) - datetime.strptime(layer["retrieved"], "%Y-%m-%dT%H:%M:%SZ")
               .replace(tzinfo=timezone.utc)).total_seconds() / 86400
        if age < max_age_days:
            log(f"[countries] fresh ({layer['count']} rows), skipping")
            return
    try:
        recs, page = [], 1
        with _client() as c:
            while True:
                r = c.get(WB_URL, params={"format": "json", "per_page": 400, "page": page})
                r.raise_for_status()
                meta, data = r.json()
                recs.extend(data)
                if page >= int(meta["pages"]):
                    break
                page += 1
        ts = now_iso()

        def fl(v):
            try:
                return float(v)
            except (TypeError, ValueError):
                return None
        rows = [(d["id"], d["name"], d["region"]["value"].strip(), d.get("capitalCity") or None,
                 fl(d.get("latitude")), fl(d.get("longitude")),
                 1 if d["region"]["value"].strip() == "Aggregates" else 0, "worldbank", ts) for d in recs]
        if not any(r[0] == "TWN" for r in rows):
            # The World Bank API has no Taiwan entry; WIOD does. Static supplement (Taipei).
            rows.append(("TWN", "Taiwan", "East Asia & Pacific", "Taipei", 25.0330, 121.5654, 0,
                         "static supplement (not in World Bank API)", ts))
        with conn:
            conn.execute("DELETE FROM countries")
            conn.executemany("INSERT INTO countries VALUES (?,?,?,?,?,?,?,?,?)", rows)
        db.set_layer(conn, "countries", "ok", None, ts, len(rows))
        log(f"[countries] stored {len(rows)} rows")
    except Exception as e:
        reason = f"{type(e).__name__}: {e}"
        have = conn.execute("SELECT COUNT(*) FROM countries").fetchone()[0]
        if have:
            prev = db.get_layer(conn, "countries") or {}
            db.set_layer(conn, "countries", "ok", f"refresh failed, using stored copy: {reason}",
                         prev.get("retrieved"), have)
        else:
            db.set_layer(conn, "countries", "unavailable", reason, None, 0)
        log(f"[countries] FAILED: {reason}")


# --------------------------------------------------------------------- WITS
def parse_wits(payload: dict, reporter: str):
    """Decode one SDMX-JSON response. Series key = colon-joined indexes into
    structure.dimensions.series (FREQ:REPORTER:PARTNER:PRODUCTCODE:INDICATOR).
    Returns (flows, totals, world_total_musd, product_names, partner_names).
    Values arrive in US$ thousand and are stored as US$ million."""
    dims = payload["structure"]["dimensions"]["series"]
    ids = [d["id"] for d in dims]
    ip, ik = ids.index("PARTNER"), ids.index("PRODUCTCODE")
    partners = [(v["id"], v["name"]) for v in dims[ip]["values"]]
    products = [(v["id"], v["name"]) for v in dims[ik]["values"]]
    flows, totals, world = [], [], None
    for key, s in payload["dataSets"][0]["series"].items():
        idx = key.split(":")
        pcode = partners[int(idx[ip])][0]
        prod = products[int(idx[ik])][0]
        obs = s.get("observations", {})
        if not obs:
            continue
        val = next(iter(obs.values()))[0]
        if val is None:
            continue
        musd = float(val) / 1000.0
        if pcode == "WLD":
            if prod == "Total":
                world = musd
            continue
        if pcode in WITS_AGGREGATES:
            continue
        pcode = WITS_ALIASES.get(pcode, pcode)
        if pcode == reporter:
            continue
        if prod == "Total":
            totals.append((pcode, musd))
        else:
            flows.append((pcode, prod, musd))
    return flows, totals, world, products, partners


class WitsIngestor:
    """One background thread, sequential, 1 s pause, 60 s timeout, resumable, per-reporter errors."""

    def __init__(self, reporters: list[str]):
        self.reporters = [r for r in reporters if r != "ROW"]
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.current: str | None = None
        self.started_at: str | None = None
        self.years: list[int] = []

    @staticmethod
    def configured_years() -> list[int]:
        raw = os.environ.get("WITS_YEARS", "2014,2022")
        out = []
        for p in raw.split(","):
            p = p.strip()
            if p.isdigit() and 1988 <= int(p) <= 2100:
                out.append(int(p))
        return out or [2014, 2022]

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> bool:
        """Start or resume. Returns False if a run is already in progress."""
        with self._lock:
            if self.running():
                return False
            self._stop.clear()
            self.years = self.configured_years()
            self.started_at = now_iso()
            self._thread = threading.Thread(target=self._run, name="wits-ingest", daemon=True)
            self._thread.start()
            return True

    def stop(self, wait: float = 3.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(wait)

    def _run(self) -> None:
        try:
            conn = db.connect()
        except Exception:
            return
        try:
            todo = [(r, y) for y in self.years for r in self.reporters]
            first = True
            with _client(60.0) as client:
                for rep, year in todo:
                    if self._stop.is_set():
                        break
                    row = conn.execute("SELECT status FROM wits_log WHERE reporter=? AND year=?",
                                       (rep, year)).fetchone()
                    if row and row["status"] == "ok":
                        continue
                    if not first and self._stop.wait(1.0):
                        break
                    first = False
                    self.current = f"{rep} {year}"
                    self._fetch_one(conn, client, rep, year)
        except Exception as e:  # last-resort guard: never take the server down
            try:
                with conn:
                    conn.execute("INSERT OR REPLACE INTO wits_log(reporter, year, status, error, fetched_at) "
                                 "VALUES (?,?,?,?,?)", ("*", 0, "error", f"worker crashed: {e}", now_iso()))
            except Exception:
                pass
        finally:
            self.current = None
            conn.close()

    def _fetch_one(self, conn, client, rep: str, year: int) -> None:
        code = WITS_REPORTER_CODE.get(rep, rep)
        ts = now_iso()
        try:
            r = client.get(WITS_URL.format(rep=code, year=year))
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:160].strip()!r}")
            try:
                payload = r.json()
            except ValueError:
                raise RuntimeError(f"non-JSON response ({len(r.content)} bytes): {r.text[:160].strip()!r}")
            flows, totals, world, products, partners = parse_wits(payload, rep)
            if not flows and not totals:
                raise RuntimeError("response contained no usable series")
            with conn:
                conn.execute("DELETE FROM wits_flows WHERE reporter=? AND year=?", (rep, year))
                conn.execute("DELETE FROM wits_totals WHERE reporter=? AND year=?", (rep, year))
                conn.executemany("INSERT OR REPLACE INTO wits_flows VALUES (?,?,?,?,?)",
                                 [(rep, year, p, pr, v) for p, pr, v in flows])
                conn.executemany("INSERT OR REPLACE INTO wits_totals VALUES (?,?,?,?)",
                                 [(rep, year, p, v) for p, v in totals])
                conn.executemany("INSERT OR IGNORE INTO wits_products VALUES (?,?)", products)
                conn.executemany("INSERT OR IGNORE INTO wits_partners VALUES (?,?)",
                                 [(WITS_ALIASES.get(i, i), n) for i, n in partners
                                  if i not in WITS_AGGREGATES])
                conn.execute("INSERT OR REPLACE INTO wits_log VALUES (?,?,?,?,?,?,?,?)",
                             (rep, year, "ok", len(flows) + len(totals), None, code, world, ts))
        except Exception as e:
            with conn:
                conn.execute("INSERT OR REPLACE INTO wits_log VALUES (?,?,?,?,?,?,?,?)",
                             (rep, year, "error", None, f"{type(e).__name__}: {e}", code, None, ts))


# ---------------------------------------------------------------------- CLI
def main(argv: list[str]) -> int:
    what = argv[1] if len(argv) > 1 else "all"
    if what not in ("all", "wiod", "ports", "countries"):
        print("usage: python -m backend.ingest [all|wiod|ports|countries]", file=sys.stderr)
        return 2
    conn = db.connect()
    db.migrate(conn)
    rc = 0
    if what in ("all", "wiod"):
        try:
            ensure_wiod()
        except Exception as e:
            print(f"[wiod] FAILED: {type(e).__name__}: {e}", file=sys.stderr)
            rc = 1
    if what in ("all", "countries"):
        fetch_countries(conn)
    if what in ("all", "ports"):
        fetch_ports(conn)
    conn.close()
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
