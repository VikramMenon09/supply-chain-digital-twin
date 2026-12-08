"""FastAPI app: routes, validation, rate limiting, logging, static frontend."""
from __future__ import annotations

import csv
import io
import json
import logging
import logging.handlers
import os
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Union

import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from . import db, ingest
from .model import IOModel, UnknownCode

VERSION = "1.0.0"
FRONTEND_DIR = db.ROOT / "frontend"
log = logging.getLogger("app")


def setup_logging() -> None:
    db.LOG_DIR.mkdir(parents=True, exist_ok=True)
    if any(isinstance(h, logging.handlers.RotatingFileHandler) for h in log.handlers):
        return
    h = logging.handlers.RotatingFileHandler(db.LOG_DIR / "app.log", maxBytes=2_000_000, backupCount=3)
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)
    log.setLevel(logging.INFO)
    log.propagate = False


class State:
    model: IOModel | None = None
    wiod_error: str | None = None
    sector_names: dict[str, str] = {}
    ingestor: ingest.WitsIngestor | None = None
    started: float = 0.0


S = State()


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    conn = db.connect()
    db.migrate(conn)
    conn.close()
    try:
        path = ingest.ensure_wiod(log=log.info)
        d = ingest.load_processed(path)
        t = time.time()
        S.model = IOModel(d["Z"], d["F"], d["x"], d["va"], list(d["countries"]), list(d["sectors"]))
        S.sector_names = dict(zip([str(c) for c in d["sectors"]], [str(c) for c in d["sector_names"]]))
        log.info("model ready: n=%d residual=%.3e build=%.2fs", S.model.n, S.model.residual, time.time() - t)
    except Exception as e:
        S.model = None
        S.wiod_error = f"{type(e).__name__}: {e}"
        log.error("WIOD unavailable: %s", S.wiod_error)
    reporters = S.model.countries if S.model else []
    S.ingestor = ingest.WitsIngestor(reporters)
    S.started = time.time()
    yield
    if S.ingestor:
        S.ingestor.stop(2.0)


app = FastAPI(title="AI Supply Chain Digital Twin", version=VERSION, lifespan=lifespan)


# ------------------------------------------------------------ errors, logging
@app.exception_handler(RequestValidationError)
async def _validation_handler(request: Request, exc: RequestValidationError):
    msgs = []
    for e in exc.errors():
        loc = ".".join(str(p) for p in e.get("loc", []) if p != "body" or len(e["loc"]) == 1)
        msgs.append(f"{loc}: {e.get('msg', 'invalid')}")
    return JSONResponse({"detail": "; ".join(msgs) or "invalid request"}, status_code=422)


@app.middleware("http")
async def _log_requests(request: Request, call_next):
    t0 = time.time()
    status = 500
    try:
        resp = await call_next(request)
        status = resp.status_code
        return resp
    finally:
        client = request.client.host if request.client else "-"
        log.info("%s %s%s -> %s %.0fms client=%s", request.method, request.url.path,
                 f"?{request.url.query}" if request.url.query else "", status,
                 (time.time() - t0) * 1000, client)


class RateLimiter:
    def __init__(self, limit: int = 30, window: float = 60.0):
        self.limit, self.window = limit, window
        self.hits: dict[str, deque] = defaultdict(deque)

    def __call__(self, request: Request) -> None:
        key = request.client.host if request.client else "-"
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            retry = max(1, int(self.window - (now - q[0])) + 1)
            raise HTTPException(429, f"Rate limit: {self.limit} requests per minute. Retry in {retry} s.",
                                headers={"Retry-After": str(retry)})
        q.append(now)


rate_limit = RateLimiter(30, 60.0)


# ------------------------------------------------------------------ helpers
def require_model() -> IOModel:
    if S.model is None:
        raise HTTPException(503, f"WIOD model is not loaded: {S.wiod_error or 'unknown error'}")
    return S.model


def country_names(conn) -> dict[str, str]:
    out = {r["iso3"]: r["name"] for r in conn.execute("SELECT iso3, name FROM countries")}
    out["ROW"] = "Rest of world"
    if S.model:
        for c in S.model.countries:
            out.setdefault(c, c)
    return out


def country_coords(conn) -> dict[str, tuple]:
    return {r["iso3"]: (r["lat"], r["lon"]) for r in conn.execute("SELECT iso3, lat, lon FROM countries")}


def layer_info(conn, name: str) -> dict:
    l = db.get_layer(conn, name)
    if not l:
        return {"status": "unavailable", "reason": "not ingested yet (run ./run.sh or python -m backend.ingest)",
                "retrieved": None, "count": 0}
    return l


def wits_status(conn) -> dict:
    ing = S.ingestor
    years = ing.years if ing and ing.years else ingest.WitsIngestor.configured_years()
    reporters = ing.reporters if ing else []
    total = len(reporters) * len(years)
    done, errors = 0, []
    rset, yset = set(reporters), set(years)
    for r in conn.execute("SELECT reporter, year, status, error FROM wits_log"):
        if r["reporter"] == "*" and r["status"] != "ok":
            errors.append({"reporter": "*", "year": r["year"], "error": r["error"]})
        elif r["reporter"] in rset and r["year"] in yset:
            if r["status"] == "ok":
                done += 1
            else:
                errors.append({"reporter": r["reporter"], "year": r["year"], "error": r["error"]})
    running = bool(ing and ing.running())
    if running:
        st = "running"
    elif total and done >= total:
        st = "done"
    elif done > 0:
        st = "partial"
    elif errors:
        st = "error"
    else:
        st = "idle"
    return {"status": st, "done": done, "total": total, "years": years, "errors": errors,
            "current": ing.current if ing and running else None}


def pydantic_msg(e: ValidationError, prefix: str = "params") -> str:
    parts = []
    for err in e.errors():
        loc = ".".join(str(p) for p in err["loc"])
        msg = err["msg"] + (" (pct is a fraction: 0.1 = 10%)" if loc.endswith("pct") else "")
        parts.append(f"{prefix}.{loc}: {msg}" if loc else f"{prefix}: {msg}")
    return "; ".join(parts)


# -------------------------------------------------------------------- health
@app.get("/api/health")
def health():
    conn = db.connect()
    try:
        ports = layer_info(conn, "ports")
        countries = layer_info(conn, "countries")
        m = S.model
        return {
            "status": "ok" if m else "degraded",
            "version": VERSION,
            "schema_version": db.SCHEMA_VERSION,
            "uptime_s": round(time.time() - S.started, 1),
            "wiod": {"loaded": m is not None, "year": 2014, "n": m.n if m else 0,
                     "leontief_residual": m.residual if m else None, "label": "historical",
                     **({"error": S.wiod_error} if S.wiod_error else {})},
            "wits": wits_status(conn),
            "ports": {"count": ports["count"] or 0, "retrieved": ports["retrieved"], "label": "cached",
                      "status": ports["status"], "reason": ports["reason"]},
            "countries": {"count": countries["count"] or 0, "retrieved": countries["retrieved"],
                          "label": "cached", "status": countries["status"], "reason": countries["reason"]},
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------- meta
@app.get("/api/meta")
def meta():
    conn = db.connect()
    try:
        m = S.model
        in_model = set(m.countries) if m else set()
        rows = conn.execute("SELECT iso3, name, lat, lon FROM countries WHERE is_aggregate = 0 "
                            "ORDER BY iso3").fetchall()
        countries = [{"iso3": r["iso3"], "name": r["name"], "lat": r["lat"], "lon": r["lon"],
                      "in_model": r["iso3"] in in_model} for r in rows]
        seen = {c["iso3"] for c in countries}
        for c in (m.countries if m else []):
            if c not in seen:
                countries.append({"iso3": c, "name": "Rest of world" if c == "ROW" else c,
                                  "lat": None, "lon": None, "in_model": True})
        sectors = [{"code": c, "name": S.sector_names.get(c, c), "is_goods": c[:1] in ("A", "B", "C")}
                   for c in (m.sectors if m else [])]
        ports, cl = layer_info(conn, "ports"), layer_info(conn, "countries")
        w = wits_status(conn)
        sources = [
            {"name": "WIOD 2016 release, year 2014 (world input-output table)", "label": "historical",
             "url": "https://dataverse.nl/api/access/datafile/199101", "retrieved": None,
             "licence": "CC BY 4.0",
             "note": "44 economies x 56 sectors, US$ million; fixed 2014 structure"},
            {"name": "World Bank WITS TradeStats", "label": "historical",
             "url": "https://wits.worldbank.org/", "retrieved": None,
             "licence": "see source terms (not verified here)",
             "note": f"bilateral exports by product group; ingest status {w['status']} "
                     f"({w['done']}/{w['total']} reporter-years); US$ thousand converted to US$ million"},
            {"name": "IMF PortWatch ports database (ArcGIS)", "label": "cached",
             "url": "https://portwatch.imf.org/", "retrieved": ports["retrieved"],
             "licence": "see source terms (not verified here)",
             "note": f"layer status {ports['status']}" + (f": {ports['reason']}" if ports["reason"] else "")},
            {"name": "World Bank API (countries)", "label": "cached",
             "url": "https://api.worldbank.org/v2/country", "retrieved": cl["retrieved"],
             "licence": "see source terms (not verified here)",
             "note": f"layer status {cl['status']}; Taiwan coordinates are a static supplement"},
        ]
        return {"countries": countries, "sectors": sectors, "sources": sources, "unit": "US$ million"}
    finally:
        conn.close()


# ------------------------------------------------------------------- network
@app.get("/api/network")
def network(layer: Literal["wiod", "wits"] = "wiod", product: str = "all", year: int | None = None,
            top: int = Query(150, ge=1, le=3000)):
    conn = db.connect()
    try:
        names, coords = country_names(conn), country_coords(conn)

        def node(iso3, exp, imp):
            la, lo = coords.get(iso3, (None, None))
            return {"iso3": iso3, "name": names.get(iso3, iso3), "lat": la, "lon": lo,
                    "exports": float(exp), "imports": float(imp)}

        if layer == "wiod":
            m = require_model()
            if year not in (None, 2014):
                raise HTTPException(404, "The WIOD layer only has year 2014.")
            if product == "all":
                F = m.flow_matrix()
            elif product == "goods":
                F = m.flow_matrix(m.goods_indices())
            elif product in m.sectors:
                F = m.flow_matrix([m.sectors.index(product)])
            else:
                raise HTTPException(404, f"Unknown WIOD product {product!r}; use all, goods or a sector code.")
            C = m.C
            order = np.argsort(-F, axis=None)[:top]
            edges = []
            for k in order:
                i, j = divmod(int(k), C)
                if F[i, j] <= 0:
                    break
                edges.append({"source": m.countries[i], "target": m.countries[j], "value": float(F[i, j])})
            nodes = [node(m.countries[i], F[i].sum(), F[:, i].sum()) for i in range(C)]
            return {"layer": "wiod", "year": 2014, "label": "historical", "unit": "US$ million",
                    "products": ["all", "goods"] + list(m.sectors), "nodes": nodes, "edges": edges}

        # WITS
        yrs = [r["year"] for r in conn.execute(
            "SELECT DISTINCT year FROM wits_log WHERE status='ok' ORDER BY year")]
        if not yrs:
            return {"layer": "wits", "status": "unavailable",
                    "reason": "WITS data not ingested yet. POST /api/ingest/wits to start the background pull."}
        y = year if year is not None else yrs[-1]
        if y not in yrs:
            return {"layer": "wits", "status": "unavailable",
                    "reason": f"no WITS data stored for {y}; available years: {yrs}"}
        prods = [r["id"] for r in conn.execute(
            "SELECT DISTINCT product AS id FROM wits_flows WHERE year=? ORDER BY 1", (y,))]
        if product == "all":
            q = ("SELECT reporter AS s, partner AS t, value_musd AS v FROM wits_totals WHERE year=? "
                 "ORDER BY value_musd DESC LIMIT ?")
            args = (y, top)
            agg = "SELECT reporter, partner, value_musd FROM wits_totals WHERE year=?"
            aargs = (y,)
        elif product in prods:
            q = ("SELECT reporter AS s, partner AS t, value_musd AS v FROM wits_flows WHERE year=? AND product=? "
                 "ORDER BY value_musd DESC LIMIT ?")
            args = (y, product, top)
            agg = "SELECT reporter, partner, value_musd FROM wits_flows WHERE year=? AND product=?"
            aargs = (y, product)
        else:
            raise HTTPException(404, f"Unknown WITS product group {product!r}; available: all, {', '.join(prods)}")
        edges = [{"source": r["s"], "target": r["t"], "value": r["v"]} for r in conn.execute(q, args)]
        exp, imp = defaultdict(float), defaultdict(float)
        for rep, par, v in conn.execute(agg, aargs):
            exp[rep] += v
            imp[par] += v
        involved = sorted({e["source"] for e in edges} | {e["target"] for e in edges})
        ing = S.ingestor
        ok_rep = conn.execute("SELECT COUNT(*) FROM wits_log WHERE status='ok' AND year=?", (y,)).fetchone()[0]
        return {"layer": "wits", "year": y, "label": "historical", "unit": "US$ million",
                "products": ["all"] + prods, "nodes": [node(i, exp[i], imp[i]) for i in involved],
                "edges": edges,
                "coverage": {"reporters_ingested": ok_rep,
                             "reporters_total": len(ing.reporters) if ing else 0,
                             "note": "imports are the sum of exports reported by ingested reporters only"}}
    finally:
        conn.close()


# --------------------------------------------------------------------- ports
@app.get("/api/ports")
def ports(country: str = "", q: str = "", limit: int = Query(100, ge=1, le=3000)):
    conn = db.connect()
    try:
        in_model = set(S.model.countries) - {"ROW"} if S.model else set()
        sql, args = "SELECT * FROM ports WHERE 1=1", []
        if country:
            sql += " AND (iso3 = ? OR LOWER(country) LIKE ?)"
            args += [country.upper(), f"%{country.lower()}%"]
        if q:
            sql += " AND (LOWER(name) LIKE ? OR LOWER(locode) LIKE ?)"
            args += [f"%{q.lower()}%", f"%{q.lower()}%"]
        sql += " ORDER BY vessel_count DESC NULLS LAST, name LIMIT ?"
        args.append(limit)
        return [{"id": r["id"], "name": r["name"], "iso3": r["iso3"], "country": r["country"],
                 "lat": r["lat"], "lon": r["lon"], "share_import": r["share_import"],
                 "share_export": r["share_export"], "vessel_count": r["vessel_count"],
                 "in_model": r["iso3"] in in_model} for r in conn.execute(sql, args)]
    finally:
        conn.close()


# -------------------------------------------------------------------- shocks
class DemandDropParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    country: str = Field(min_length=3, max_length=3)
    sectors: Union[Literal["all"], list[str]] = "all"
    pct: float = Field(gt=0, le=1, description="fraction 0..1 (0.1 = 10%)")

    @model_validator(mode="after")
    def _nonempty(self):
        if isinstance(self.sectors, list) and not self.sectors:
            raise ValueError("sectors must be 'all' or a non-empty list of sector codes")
        return self


class ExportBanParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exporter: str = Field(min_length=3, max_length=3)
    sectors: Union[Literal["all"], list[str]] = "all"
    destinations: Union[Literal["all"], list[str]] = "all"
    pct: float = Field(gt=0, le=1, description="fraction 0..1 (0.5 = 50%)")

    @model_validator(mode="after")
    def _nonempty(self):
        for name in ("sectors", "destinations"):
            v = getattr(self, name)
            if isinstance(v, list) and not v:
                raise ValueError(f"{name} must be 'all' or a non-empty list")
        return self


class PortClosureParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    port_id: str = Field(min_length=1, max_length=40)
    days: float = Field(gt=0, le=365)
    direction: Literal["both", "imports", "exports"] = "both"


class ShockRequest(BaseModel):
    type: Literal["demand_drop", "export_ban", "port_closure"]
    params: dict


SID = PathParam(ge=1, le=2**62)


class ScenarioRequest(ShockRequest):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name", mode="before")
    @classmethod
    def _strip_name(cls, v):
        return v.strip() if isinstance(v, str) else v


class SettingsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phi_low: float = Field(ge=0, le=1)
    phi_central: float = Field(ge=0, le=1)
    phi_high: float = Field(ge=0, le=1)
    maritime_share: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _ordered(self):
        if not (self.phi_low <= self.phi_central <= self.phi_high):
            raise ValueError("phi_low <= phi_central <= phi_high is required")
        return self


def run_shock(stype: str, params: dict) -> dict:
    t0 = time.perf_counter()
    m = require_model()
    conn = db.connect()
    try:
        st = db.get_settings(conn)
        phi = (st["phi_low"], st["phi_central"], st["phi_high"])
        names = country_names(conn)
        resolved = None
        try:
            if stype == "demand_drop":
                p = DemandDropParams.model_validate(params)
                out = m.demand_drop(p.country.upper(), p.sectors, p.pct)
                labels = {"io_structure": "historical (WIOD 2014)", "upstream": "historical structure, hypothetical shock",
                          "downstream": "not modelled for a demand drop", "band": "none (exact under model assumptions)"}
                assumptions = [
                    f"Final demand of {p.country.upper()} for the chosen sectors falls by {p.pct * 100:g}% for every supplying economy.",
                    "Only upstream (supplier) effects are computed, with the fixed 2014 Leontief technical coefficients.",
                    "No price, inventory or substitution response, and no change in trade patterns.",
                ]
                params_out = {"country": p.country.upper(), "sectors": p.sectors, "pct": p.pct}
            elif stype == "export_ban":
                p = ExportBanParams.model_validate(params)
                out = m.export_ban(p.exporter.upper(), p.sectors, p.destinations if p.destinations == "all"
                                   else [d.upper() for d in p.destinations], p.pct, phi)
                labels = {"io_structure": "historical (WIOD 2014)", "upstream": "historical structure, hypothetical shock",
                          "downstream": "estimated", "band": "estimated"}
                assumptions = [
                    f"{p.exporter.upper()} cuts deliveries of the chosen sectors by {p.pct * 100:g}% to the chosen destinations (never to itself).",
                    "Upstream effect: hypothetical extraction from the Leontief model with the fixed 2014 coefficients.",
                    f"Downstream effect: Ghosh propagation of lost inputs, reported at pass-through {phi[0]:g} / {phi[1]:g} / {phi[2]:g} (low / central / high). Ghosh is an upper-bound style allocation, not a forecast.",
                    "The band covers the pass-through assumption only. No substitution, stockpiles or re-routing.",
                ]
                params_out = {"exporter": p.exporter.upper(), "sectors": p.sectors,
                              "destinations": p.destinations, "pct": p.pct}
            else:
                p = PortClosureParams.model_validate(params)
                r = conn.execute("SELECT * FROM ports WHERE id = ?", (p.port_id,)).fetchone()
                if not r:
                    raise HTTPException(404, f"Unknown port id {p.port_id!r}")
                if r["iso3"] not in m.countries or r["iso3"] == "ROW":
                    raise HTTPException(422, f"{r['name']} ({r['country']}, {r['iso3']}) is not one of the 43 modelled "
                                             "economies; it sits inside the rest-of-world aggregate, so it cannot be simulated.")
                out = m.port_closure(r["iso3"], r["share_export"] or 0.0, r["share_import"] or 0.0, p.days,
                                     p.direction, st["maritime_share"], phi)
                labels = {"io_structure": "historical (WIOD 2014)", "port_shares": "cached (PortWatch)",
                          "maritime_share": "estimated", "upstream": "estimated (scales with the maritime share setting)",
                          "downstream": "estimated", "band": "estimated"}
                tx = (r["share_export"] or 0) / 100 * p.days / 365 * st["maritime_share"]
                tm = (r["share_import"] or 0) / 100 * p.days / 365 * st["maritime_share"]
                assumptions = [
                    f"{r['name']} handles {r['share_export'] or 0:g}% of {r['iso3']}'s maritime exports and {r['share_import'] or 0:g}% of its maritime imports (PortWatch).",
                    f"A {p.days:g}-day closure removes {tx * 100:.3g}% of goods exports and {tm * 100:.3g}% of goods imports (share x days/365 x maritime share {st['maritime_share']:g}).",
                    f"Maritime share of trade is an estimate ({st['maritime_share']:g}); the band uses +/- 0.1 on it combined with pass-through {phi[0]:g} / {phi[1]:g} / {phi[2]:g}.",
                    "Goods sectors only; no rerouting through other ports, no air or land substitution.",
                ]
                params_out = {"port_id": p.port_id, "days": p.days, "direction": p.direction}
                resolved = {"port": r["name"], "iso3": r["iso3"], "share_export": r["share_export"],
                            "share_import": r["share_import"], "theta_export": tx, "theta_import": tm}
        except ValidationError as e:
            raise HTTPException(422, pydantic_msg(e))
        except UnknownCode as e:
            raise HTTPException(404, str(e.args[0]))
        except ValueError as e:
            raise HTTPException(422, str(e))
        for r in out["by_country"]:
            r["name"] = names.get(r["iso3"], r["iso3"])
        for r in out["by_sector"]:
            r["name"] = S.sector_names.get(r["code"], r["code"])
        for r in out["top_rows"]:
            r["sector_name"] = S.sector_names.get(r["sector_code"], r["sector_code"])
        res = {"type": stype, "params": params_out, **out, "labels": labels, "assumptions": assumptions,
               "units": {"d_output": "US$ million", "d_va": "US$ million", "pct_output": "percent",
                         "pct_world_output": "percent", "band": "US$ million; low = low pass-through (mildest loss), "
                                                                "high = full pass-through"}}
        if resolved:
            res["resolved"] = resolved
        res["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return res
    finally:
        conn.close()


@app.post("/api/shock")
def post_shock(req: ShockRequest, _=Depends(rate_limit)):
    return run_shock(req.type, req.params)


# ----------------------------------------------------------------- scenarios
def _scenario_row(r, full: bool = True) -> dict:
    res = json.loads(r["result"])
    d = {"id": r["id"], "name": r["name"], "type": r["type"], "params": json.loads(r["params"]),
         "created_at": r["created_at"], "summary": res["summary"], "band": res["band"]}
    if full:
        d["result"] = res
    return d


@app.post("/api/scenarios")
def create_scenario(req: ScenarioRequest, _=Depends(rate_limit)):
    result = run_shock(req.type, req.params)
    conn = db.connect()
    try:
        with conn:
            cur = conn.execute("INSERT INTO scenarios(name, type, params, result, created_at) VALUES (?,?,?,?,?)",
                               (req.name.strip(), req.type, json.dumps(result["params"]), json.dumps(result),
                                ingest.now_iso()))
        return _scenario_row(conn.execute("SELECT * FROM scenarios WHERE id=?", (cur.lastrowid,)).fetchone())
    finally:
        conn.close()


@app.get("/api/scenarios")
def list_scenarios(q: str = ""):
    conn = db.connect()
    try:
        if q:
            rows = conn.execute("SELECT * FROM scenarios WHERE LOWER(name) LIKE ? OR LOWER(type) LIKE ? "
                                "ORDER BY id DESC", (f"%{q.lower()}%", f"%{q.lower()}%")).fetchall()
        else:
            rows = conn.execute("SELECT * FROM scenarios ORDER BY id DESC").fetchall()
        return [_scenario_row(r, full=False) for r in rows]
    finally:
        conn.close()


def _get_scenario(conn, sid: int):
    r = conn.execute("SELECT * FROM scenarios WHERE id=?", (sid,)).fetchone()
    if not r:
        raise HTTPException(404, f"Scenario {sid} not found")
    return r


@app.get("/api/scenarios/{sid}")
def get_scenario(sid: int = SID):
    conn = db.connect()
    try:
        return _scenario_row(_get_scenario(conn, sid))
    finally:
        conn.close()


@app.delete("/api/scenarios/{sid}")
def delete_scenario(sid: int = SID):
    conn = db.connect()
    try:
        _get_scenario(conn, sid)
        with conn:
            conn.execute("DELETE FROM scenarios WHERE id=?", (sid,))
        return {"deleted": sid}
    finally:
        conn.close()


def _csv_safe(v):
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


@app.get("/api/scenarios/{sid}/export.csv")
def export_scenario(sid: int = SID):
    conn = db.connect()
    try:
        r = _get_scenario(conn, sid)
    finally:
        conn.close()
    res = json.loads(r["result"])
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["scenario", _csv_safe(r["name"]), "type", r["type"], "created_at", r["created_at"]])
    w.writerow(["world_d_output_usd_m", res["summary"]["d_output"], "pct_world_output", res["summary"]["pct_world_output"]])
    band = res.get("band") or {}
    w.writerow(["band_low_usd_m", band.get("low"), "band_central_usd_m", band.get("central"), "band_high_usd_m", band.get("high")])
    w.writerow([])
    w.writerow(["data_labels (which figures are measured and which depend on an assumption)"])
    for k, v in (res.get("labels") or {}).items():
        w.writerow([k, _csv_safe(str(v))])
    w.writerow([])
    w.writerow(["assumptions"])
    for a in res.get("assumptions") or []:
        w.writerow([_csv_safe(str(a))])
    w.writerow(["note", "Educational model, not a forecast. Input-output structure is from 2014 (WIOD)."])
    w.writerow([])
    w.writerow(["by_country"])
    w.writerow(["iso3", "name", "d_output_usd_m", "d_va_usd_m", "pct_output", "upstream_usd_m", "downstream_usd_m"])
    for c in res["by_country"]:
        w.writerow([c["iso3"], _csv_safe(c["name"]), c["d_output"], c["d_va"], c["pct_output"],
                    c["upstream"], c["downstream"]])
    w.writerow([])
    w.writerow(["top_rows"])
    w.writerow(["iso3", "sector_code", "sector_name", "d_output_usd_m", "pct_output"])
    for t in res["top_rows"]:
        w.writerow([t["iso3"], t["sector_code"], _csv_safe(t["sector_name"]), t["d_output"], t["pct_output"]])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="scenario-{sid}.csv"'})


@app.get("/api/compare")
def compare(a: int = Query(ge=1, le=2**62), b: int = Query(ge=1, le=2**62)):
    conn = db.connect()
    try:
        ra, rb = _get_scenario(conn, a), _get_scenario(conn, b)
    finally:
        conn.close()
    A, B = json.loads(ra["result"]), json.loads(rb["result"])
    ca = {c["iso3"]: c for c in A["by_country"]}
    cb = {c["iso3"]: c for c in B["by_country"]}
    rows = []
    for iso in sorted(set(ca) | set(cb)):
        x, y = ca.get(iso), cb.get(iso)
        rows.append({"iso3": iso, "name": (x or y)["name"],
                     "a_d_output": x["d_output"] if x else 0.0, "b_d_output": y["d_output"] if y else 0.0,
                     "a_pct_output": x["pct_output"] if x else 0.0, "b_pct_output": y["pct_output"] if y else 0.0,
                     "diff": (y["d_output"] if y else 0.0) - (x["d_output"] if x else 0.0)})
    rows.sort(key=lambda r: min(r["a_d_output"], r["b_d_output"]))
    return {"a": {"id": a, "name": ra["name"], "type": ra["type"], "summary": A["summary"], "band": A["band"]},
            "b": {"id": b, "name": rb["name"], "type": rb["type"], "summary": B["summary"], "band": B["band"]},
            "countries": rows}


# ------------------------------------------------------------------ settings
@app.get("/api/settings")
def get_settings():
    conn = db.connect()
    try:
        return db.get_settings(conn)
    finally:
        conn.close()


@app.put("/api/settings")
def put_settings(body: SettingsBody):
    conn = db.connect()
    try:
        db.put_settings(conn, body.model_dump())
        return db.get_settings(conn)
    finally:
        conn.close()


# -------------------------------------------------------------------- ingest
@app.post("/api/ingest/wits")
def ingest_wits():
    require_model()
    started = S.ingestor.start()
    conn = db.connect()
    try:
        return {"started": started,
                "message": "WITS ingestion started" if started else "WITS ingestion is already running",
                **wits_status(conn)}
    finally:
        conn.close()


@app.get("/api/ingest/status")
def ingest_status():
    conn = db.connect()
    try:
        st = wits_status(conn)
        st["pause_s"] = 1.0
        st["started_at"] = S.ingestor.started_at if S.ingestor else None
        return st
    finally:
        conn.close()


# ---------------------------------------------------------------- validation
@app.get("/api/validation")
def validation():
    conn = db.connect()
    try:
        reps = [r["reporter"] for r in conn.execute(
            "SELECT reporter FROM wits_log WHERE status='ok' AND year=2014 ORDER BY reporter")]
        if not reps:
            return {"status": "unavailable",
                    "reason": "WITS 2014 is not ingested yet (POST /api/ingest/wits with 2014 in WITS_YEARS)"}
        m = require_model()
        F = m.flow_matrix(m.goods_indices())
        ci = {c: i for i, c in enumerate(m.countries)}
        wiod, wits, pairs = [], [], []
        for r in conn.execute("SELECT reporter, partner, value_musd FROM wits_totals WHERE year=2014"):
            i, j = ci.get(r["reporter"]), ci.get(r["partner"])
            if i is None or j is None or "ROW" in (r["reporter"], r["partner"]):
                continue
            a, b = F[i, j], r["value_musd"]
            if a > 0 and b > 0:
                wiod.append(a)
                wits.append(b)
                pairs.append((r["reporter"], r["partner"], a, b))
        if len(pairs) < 3:
            return {"status": "unavailable", "reason": f"only {len(pairs)} comparable pairs so far"}
        a, b = np.array(wiod), np.array(wits)
        ratio = a / b
        worst = sorted(pairs, key=lambda p: abs(np.log(p[2] / p[3])), reverse=True)[:5]
        return {
            "status": "ok", "year": 2014, "n_pairs": len(pairs), "n_reporters": len(reps), "reporters": reps,
            "pearson_r_log": float(np.corrcoef(np.log(a), np.log(b))[0, 1]),
            "median_ratio": float(np.median(ratio)),
            "ratio_p25": float(np.percentile(ratio, 25)), "ratio_p75": float(np.percentile(ratio, 75)),
            "wiod_total_usd_m": float(a.sum()), "wits_total_usd_m": float(b.sum()),
            "scope": {"wiod": "deliveries of goods sectors (A*, B, C*) from the exporting economy to the partner, "
                              "intermediate plus final use, US$ million",
                      "wits": "WITS TradeStats merchandise exports, product group 'Total' (all merchandise), "
                              "reporter to partner, US$ million",
                      "why": "WITS Total covers merchandise only, so it matches WIOD's goods sectors and not services.",
                      "pairs": "only pairs where both economies are among the 43 WIOD economies and both values are positive; "
                               "partner ROW excluded; coverage grows as more reporters are ingested"},
            "caveats": ["WIOD is in basic prices, WITS exports are reported FOB; WIOD allocates re-exports and "
                        "trade margins differently from customs records, so a ratio below or above 1 is expected."],
            "largest_log_gaps": [{"reporter": p[0], "partner": p[1], "wiod": float(p[2]), "wits": float(p[3])}
                                 for p in worst],
            "label": "historical",
        }
    finally:
        conn.close()


# ------------------------------------------------------------------- frontend
PLACEHOLDER = "Frontend not built yet: frontend/index.html is missing. The API is live at /api/health."


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    if path.startswith("api/") or path == "api":
        raise HTTPException(404, f"Unknown API route /{path}")
    if "\x00" in path:
        raise HTTPException(404, "Not found")
    root = FRONTEND_DIR.resolve()
    index = root / "index.html"
    if not index.is_file():
        if path in ("", "index.html"):
            return PlainTextResponse(PLACEHOLDER)
        raise HTTPException(404, "Not found")
    target = (root / path).resolve() if path else index
    if target.is_dir():
        target = target / "index.html"
    if root not in target.parents and target != root:
        raise HTTPException(404, "Not found")
    if not target.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(target, headers={"Cache-Control": "no-cache"})
