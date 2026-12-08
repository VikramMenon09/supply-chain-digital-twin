"""HTTP API tests: FastAPI TestClient against the real app, real WIOD model and a temporary
copy of the database (see conftest.py). Contract source: ARCHITECTURE.md, "API contract"."""
from __future__ import annotations

import csv
import io
import sqlite3
from types import SimpleNamespace

import numpy as np
import pytest

pytestmark = pytest.mark.real

SHOCK_KEYS = {"type", "params", "summary", "band", "by_country", "by_sector", "top_rows", "edges",
              "labels", "assumptions", "elapsed_ms"}
COUNTRY_KEYS = {"iso3", "name", "d_output", "d_va", "pct_output", "upstream", "downstream"}
SECTOR_KEYS = {"code", "name", "d_output", "d_va"}
ROW_KEYS = {"iso3", "sector_code", "sector_name", "d_output", "pct_output"}
EDGE_KEYS = {"source", "target", "d_value"}

DEMAND = {"type": "demand_drop", "params": {"country": "DEU", "sectors": "all", "pct": 0.1}}
BAN = {"type": "export_ban",
       "params": {"exporter": "CHN", "sectors": "all", "destinations": "all", "pct": 0.3}}


def post_shock(api, body):
    return api.post("/api/shock", json=body)


def modelled_port(api):
    r = api.get("/api/ports", params={"country": "NLD", "limit": 5})
    ports = [p for p in r.json() if p["in_model"] and p["share_export"] is not None]
    assert ports, "expected at least one stored Dutch port"
    return ports[0]


def unmodelled_port(api):
    r = api.get("/api/ports", params={"limit": 3000})
    ports = [p for p in r.json() if not p["in_model"]]
    assert ports, "expected stored ports outside the 43 modelled economies"
    return ports[0]


# ---------------------------------------------------------------------------- health, meta
class TestHealthAndMeta:
    def test_health_reports_loaded_model_with_small_residual(self, api):
        j = api.get("/api/health").json()
        assert j["status"] == "ok"
        assert set(j) >= {"status", "version", "wiod", "wits", "ports"}
        assert j["wiod"]["loaded"] is True
        assert j["wiod"]["year"] == 2014
        assert j["wiod"]["n"] == 2464
        assert j["wiod"]["leontief_residual"] < 1e-6
        assert j["wiod"]["label"] == "historical"
        assert j["wits"]["status"] in {"idle", "running", "done", "error", "partial"}
        assert set(j["wits"]) >= {"status", "done", "total", "years", "errors"}
        assert j["ports"]["count"] > 0 and j["ports"]["label"] == "cached"

    def test_meta_has_44_model_economies_and_56_sectors(self, api):
        j = api.get("/api/meta").json()
        in_model = [c for c in j["countries"] if c["in_model"]]
        assert len(in_model) == 44
        assert {"NLD", "CHN", "USA", "ROW"} <= {c["iso3"] for c in in_model}
        assert len(j["sectors"]) == 56
        assert all(set(s) >= {"code", "name", "is_goods"} for s in j["sectors"])
        assert sum(s["is_goods"] for s in j["sectors"]) == 23
        assert j["unit"] == "US$ million"
        assert {s["label"] for s in j["sources"]} <= {"historical", "cached", "estimated"}
        assert all(set(s) >= {"name", "label", "url", "retrieved", "licence", "note"} for s in j["sources"])

    def test_unknown_api_route_is_404_not_the_frontend(self, api):
        r = api.get("/api/definitely-not-a-route")
        assert r.status_code == 404

    def test_frontend_route_does_not_serve_files_outside_the_frontend_dir(self, api):
        for path in ("/%2e%2e/backend/app.py", "/..%2fbackend%2fapp.py", "/../backend/app.py"):
            r = api.get(path)
            assert "def run_shock" not in r.text


# ---------------------------------------------------------------------------- network & ports
class TestNetworkAndPorts:
    def test_wiod_network_shape_and_ordering(self, api):
        j = api.get("/api/network", params={"layer": "wiod", "top": 20}).json()
        assert j["layer"] == "wiod" and j["year"] == 2014 and j["label"] == "historical"
        assert len(j["edges"]) == 20 and len(j["nodes"]) == 44
        values = [e["value"] for e in j["edges"]]
        assert values == sorted(values, reverse=True) and values[-1] > 0
        assert all(e["source"] != e["target"] for e in j["edges"])
        assert set(j["nodes"][0]) == {"iso3", "name", "lat", "lon", "exports", "imports"}
        assert "all" in j["products"] and "goods" in j["products"]

    def test_wiod_network_goods_is_smaller_than_all(self, api):
        a = api.get("/api/network", params={"layer": "wiod", "top": 1}).json()["edges"][0]["value"]
        g = api.get("/api/network", params={"layer": "wiod", "product": "goods", "top": 1}).json()["edges"][0]["value"]
        assert 0 < g < a

    def test_wiod_network_unknown_product_and_year_are_404(self, api):
        assert api.get("/api/network", params={"product": "NOPE"}).status_code == 404
        assert api.get("/api/network", params={"year": 1999}).status_code == 404

    def test_network_rejects_bad_layer_and_top(self, api):
        assert api.get("/api/network", params={"layer": "nope"}).status_code == 422
        assert api.get("/api/network", params={"top": 0}).status_code == 422

    def test_ports_filter_by_country_and_query(self, api):
        r = api.get("/api/ports", params={"country": "NLD", "limit": 50})
        assert r.status_code == 200
        ports = r.json()
        assert ports and all(p["iso3"] == "NLD" for p in ports)
        assert set(ports[0]) == {"id", "name", "iso3", "country", "lat", "lon", "share_import",
                                 "share_export", "vessel_count", "in_model"}
        assert all(p["in_model"] for p in ports)
        q = api.get("/api/ports", params={"q": "rotterdam"}).json()
        assert q and any("rotterdam" in p["name"].lower() for p in q)

    def test_ports_limit_is_respected(self, api):
        assert len(api.get("/api/ports", params={"limit": 3}).json()) == 3
        assert api.get("/api/ports", params={"limit": 0}).status_code == 422


# ---------------------------------------------------------------------------- shocks
class TestShockContract:
    @pytest.mark.parametrize("body", [DEMAND, BAN], ids=["demand_drop", "export_ban"])
    def test_shock_returns_all_contract_fields(self, api, body):
        r = post_shock(api, body)
        assert r.status_code == 200, r.text
        j = r.json()
        assert set(j) >= SHOCK_KEYS
        assert j["type"] == body["type"]
        assert set(j["summary"]) == {"d_output", "d_va", "pct_world_output"}
        assert set(j["band"]) == {"low", "central", "high"}
        assert len(j["by_country"]) == 44 and all(set(r) >= COUNTRY_KEYS for r in j["by_country"])
        assert len(j["by_sector"]) == 56 and all(set(r) >= SECTOR_KEYS for r in j["by_sector"])
        assert 0 < len(j["top_rows"]) <= 50 and all(set(r) >= ROW_KEYS for r in j["top_rows"])
        assert 0 < len(j["edges"]) <= 100 and all(set(e) == EDGE_KEYS for e in j["edges"])
        assert j["assumptions"] and all(isinstance(a, str) and a for a in j["assumptions"])
        assert isinstance(j["labels"], dict) and j["labels"]
        assert j["summary"]["d_output"] < 0 and j["elapsed_ms"] >= 0
        assert all(r["name"] and r["name"] != "" for r in j["by_country"])
        assert all(r["name"] for r in j["by_sector"])

    def test_port_closure_returns_all_contract_fields(self, api):
        port = modelled_port(api)
        body = {"type": "port_closure", "params": {"port_id": port["id"], "days": 14, "direction": "both"}}
        r = post_shock(api, body)
        assert r.status_code == 200, r.text
        j = r.json()
        assert set(j) >= SHOCK_KEYS | {"resolved"}
        assert j["params"]["port_id"] == port["id"]
        assert j["resolved"]["iso3"] == "NLD"
        assert j["labels"]["maritime_share"] == "estimated"
        assert j["labels"]["port_shares"].startswith("cached")
        assert j["band"]["high"] <= j["band"]["central"] <= j["band"]["low"] <= 0
        assert j["summary"]["d_output"] == pytest.approx(j["band"]["central"])

    def test_labels_mark_downstream_as_estimated_for_ban_but_not_for_demand_drop(self, api):
        ban = post_shock(api, BAN).json()["labels"]
        dd = post_shock(api, DEMAND).json()["labels"]
        assert ban["downstream"] == "estimated" and ban["band"] == "estimated"
        assert "not modelled" in dd["downstream"]
        assert "historical" in ban["io_structure"] and "historical" in dd["io_structure"]

    def test_demand_drop_by_country_sums_to_summary(self, api):
        j = post_shock(api, DEMAND).json()
        assert sum(r["d_output"] for r in j["by_country"]) == pytest.approx(j["summary"]["d_output"], rel=1e-9)
        assert sum(r["d_va"] for r in j["by_country"]) == pytest.approx(j["summary"]["d_va"], rel=1e-9)

    def test_demand_drop_with_sector_list_is_smaller_than_all(self, api):
        allj = post_shock(api, DEMAND).json()
        one = post_shock(api, {"type": "demand_drop",
                               "params": {"country": "DEU", "sectors": ["C20"], "pct": 0.1}}).json()
        assert allj["summary"]["d_output"] < one["summary"]["d_output"] < 0

    def test_http_demand_drop_is_linear_in_pct(self, api):
        a = post_shock(api, {"type": "demand_drop", "params": {"country": "USA", "pct": 0.1}}).json()
        b = post_shock(api, {"type": "demand_drop", "params": {"country": "USA", "pct": 0.2}}).json()
        assert b["summary"]["d_output"] == pytest.approx(2 * a["summary"]["d_output"], rel=1e-9)

    def test_ban_to_listed_destinations_only(self, api):
        everyone = post_shock(api, BAN).json()["summary"]["d_output"]
        some = post_shock(api, {"type": "export_ban", "params": {
            "exporter": "CHN", "sectors": "all", "destinations": ["USA"], "pct": 0.3}}).json()
        assert everyone < some["summary"]["d_output"] < 0
        assert some["params"]["destinations"] == ["USA"]

    def test_settings_pass_through_changes_the_band_through_the_api(self, api):
        r = api.put("/api/settings", json={"phi_low": 0.0, "phi_central": 0.0, "phi_high": 0.0,
                                           "maritime_share": 0.8})
        assert r.status_code == 200
        j = post_shock(api, BAN).json()
        assert j["band"]["low"] == pytest.approx(j["band"]["central"]) == pytest.approx(j["band"]["high"])
        assert all(abs(c["downstream"]) < 1e-9 for c in j["by_country"])

    def test_maritime_share_setting_scales_port_closure(self, api):
        port = modelled_port(api)
        body = {"type": "port_closure", "params": {"port_id": port["id"], "days": 30, "direction": "both"}}
        base = post_shock(api, body).json()
        api.put("/api/settings", json={"phi_low": 0.25, "phi_central": 0.5, "phi_high": 1.0,
                                       "maritime_share": 0.4})
        half = post_shock(api, body).json()
        assert half["resolved"]["theta_export"] == pytest.approx(base["resolved"]["theta_export"] / 2)
        assert abs(half["summary"]["d_output"]) < abs(base["summary"]["d_output"])


class TestShockValidation:
    @pytest.mark.parametrize("pct", [1.01, 5, 100])
    def test_demand_drop_pct_above_one_is_422(self, api, pct):
        r = post_shock(api, {"type": "demand_drop", "params": {"country": "DEU", "pct": pct}})
        assert r.status_code == 422
        assert "pct" in r.json()["detail"]

    @pytest.mark.parametrize("pct", [1.01, 50])
    def test_export_ban_pct_above_one_is_422(self, api, pct):
        r = post_shock(api, {"type": "export_ban", "params": {"exporter": "CHN", "pct": pct}})
        assert r.status_code == 422 and "pct" in r.json()["detail"]

    @pytest.mark.parametrize("pct", [0, -0.1])
    def test_non_positive_pct_is_422(self, api, pct):
        assert post_shock(api, {"type": "demand_drop", "params": {"country": "DEU", "pct": pct}}).status_code == 422

    def test_pct_of_exactly_one_is_allowed(self, api):
        r = post_shock(api, {"type": "demand_drop", "params": {"country": "DEU", "pct": 1.0}})
        assert r.status_code == 200

    @pytest.mark.parametrize("body", [
        {"type": "teleport", "params": {}},
        {"type": "demand_drop"},
        {"type": "demand_drop", "params": {"country": "DEU"}},
        {"type": "demand_drop", "params": {"pct": 0.1}},
        {"type": "demand_drop", "params": {"country": "DEUX", "pct": 0.1}},
        {"type": "demand_drop", "params": {"country": "DEU", "pct": 0.1, "surprise": 1}},
        {"type": "demand_drop", "params": {"country": "DEU", "pct": 0.1, "sectors": []}},
        {"type": "export_ban", "params": {"exporter": "CHN", "pct": 0.1, "destinations": []}},
        {"type": "export_ban", "params": {"exporter": "CHN", "pct": 0.1, "destinations": ["CHN"]}},
        {"type": "port_closure", "params": {"port_id": "x", "days": 0}},
        {"type": "port_closure", "params": {"port_id": "x", "days": 366}},
        {"type": "port_closure", "params": {"port_id": "x", "days": 5, "direction": "sideways"}},
    ], ids=lambda b: f"{b.get('type')}-{sorted(b.get('params', {}))}-{str(b.get('params'))[-25:]}")
    def test_malformed_requests_are_422(self, api, body):
        r = post_shock(api, body)
        assert r.status_code == 422, r.text
        assert r.json()["detail"]

    def test_not_json_object_is_422(self, api):
        assert api.post("/api/shock", content="not json", headers={"content-type": "application/json"}).status_code == 422

    def test_unknown_country_is_404(self, api):
        r = post_shock(api, {"type": "demand_drop", "params": {"country": "ZZZ", "pct": 0.1}})
        assert r.status_code == 404 and "ZZZ" in r.json()["detail"]
        r = post_shock(api, {"type": "export_ban", "params": {"exporter": "ZZZ", "pct": 0.1}})
        assert r.status_code == 404

    def test_unknown_destination_is_404(self, api):
        r = post_shock(api, {"type": "export_ban", "params": {"exporter": "CHN", "pct": 0.1,
                                                              "destinations": ["ZZZ"]}})
        assert r.status_code == 404

    def test_unknown_sector_is_404(self, api):
        r = post_shock(api, {"type": "demand_drop", "params": {"country": "DEU", "sectors": ["Q99"], "pct": 0.1}})
        assert r.status_code == 404 and "Q99" in r.json()["detail"]
        r = post_shock(api, {"type": "export_ban", "params": {"exporter": "CHN", "sectors": ["Q99"], "pct": 0.1}})
        assert r.status_code == 404

    def test_unknown_port_is_404(self, api):
        r = post_shock(api, {"type": "port_closure", "params": {"port_id": "port-does-not-exist", "days": 7}})
        assert r.status_code == 404 and "port-does-not-exist" in r.json()["detail"]

    def test_port_of_a_country_outside_the_model_is_refused_with_a_clear_message(self, api):
        port = unmodelled_port(api)
        r = post_shock(api, {"type": "port_closure", "params": {"port_id": port["id"], "days": 7}})
        assert r.status_code == 422, r.text
        detail = r.json()["detail"].lower()
        assert "rest-of-world" in detail and port["name"].lower() in detail


# ---------------------------------------------------------------------------- settings
class TestSettings:
    def test_defaults(self, api):
        assert api.get("/api/settings").json() == {"phi_low": 0.25, "phi_central": 0.5, "phi_high": 1.0,
                                                   "maritime_share": 0.8}

    def test_put_then_get_round_trip(self, api):
        body = {"phi_low": 0.1, "phi_central": 0.3, "phi_high": 0.9, "maritime_share": 0.6}
        assert api.put("/api/settings", json=body).json() == body
        assert api.get("/api/settings").json() == body

    @pytest.mark.parametrize("body", [
        {"phi_low": 0.6, "phi_central": 0.5, "phi_high": 1.0, "maritime_share": 0.8},   # low > central
        {"phi_low": 0.25, "phi_central": 0.9, "phi_high": 0.5, "maritime_share": 0.8},  # central > high
        {"phi_low": 0.25, "phi_central": 0.5, "phi_high": 1.5, "maritime_share": 0.8},  # above 1
        {"phi_low": -0.1, "phi_central": 0.5, "phi_high": 1.0, "maritime_share": 0.8},  # below 0
        {"phi_low": 0.25, "phi_central": 0.5, "phi_high": 1.0, "maritime_share": 1.2},
        {"phi_low": 0.25, "phi_central": 0.5, "phi_high": 1.0},                          # missing field
    ], ids=["low>central", "central>high", "high>1", "low<0", "maritime>1", "missing"])
    def test_invalid_settings_are_422_and_not_stored(self, api, body):
        assert api.put("/api/settings", json=body).status_code == 422
        assert api.get("/api/settings").json()["phi_central"] == 0.5

    def test_equal_phi_values_are_allowed(self, api):
        body = {"phi_low": 0.5, "phi_central": 0.5, "phi_high": 0.5, "maritime_share": 0.0}
        assert api.put("/api/settings", json=body).status_code == 200


# ---------------------------------------------------------------------------- scenarios
class TestScenarios:
    def save(self, api, name, body=DEMAND):
        r = api.post("/api/scenarios", json={"name": name, **body})
        assert r.status_code == 200, r.text
        return r.json()

    def test_save_returns_the_stored_scenario_with_full_result(self, api):
        j = self.save(api, "Germany demand -10%")
        assert isinstance(j["id"], int) and j["name"] == "Germany demand -10%"
        assert j["type"] == "demand_drop" and j["params"]["country"] == "DEU"
        assert j["created_at"].endswith("Z")
        assert set(j["result"]) >= SHOCK_KEYS
        assert j["summary"] == j["result"]["summary"] and j["band"] == j["result"]["band"]

    def test_saved_result_equals_a_fresh_shock_run(self, api):
        saved = self.save(api, "ban", BAN)["result"]
        fresh = post_shock(api, BAN).json()
        assert saved["summary"] == pytest.approx(fresh["summary"])
        assert saved["by_country"] == fresh["by_country"]

    def test_list_is_newest_first_and_omits_the_heavy_result(self, api):
        a = self.save(api, "first")
        b = self.save(api, "second", BAN)
        rows = api.get("/api/scenarios").json()
        assert [r["id"] for r in rows] == [b["id"], a["id"]]
        assert all("result" not in r for r in rows)
        assert set(rows[0]) == {"id", "name", "type", "params", "created_at", "summary", "band"}

    def test_search_matches_name_and_type_case_insensitively(self, api):
        self.save(api, "Suez Canal Blockage")
        self.save(api, "chip export ban", BAN)
        assert [r["name"] for r in api.get("/api/scenarios", params={"q": "suez"}).json()] == ["Suez Canal Blockage"]
        assert [r["name"] for r in api.get("/api/scenarios", params={"q": "EXPORT_BAN"}).json()] == ["chip export ban"]
        assert api.get("/api/scenarios", params={"q": "zzz-no-match"}).json() == []

    def test_get_by_id_and_404(self, api):
        s = self.save(api, "one")
        got = api.get(f"/api/scenarios/{s['id']}").json()
        assert got["id"] == s["id"] and got["result"]["summary"] == s["result"]["summary"]
        assert api.get("/api/scenarios/999999").status_code == 404
        assert api.get("/api/scenarios/not-a-number").status_code == 422

    def test_delete_removes_it_and_a_second_delete_is_404(self, api):
        s = self.save(api, "to delete")
        r = api.delete(f"/api/scenarios/{s['id']}")
        assert r.status_code == 200 and r.json() == {"deleted": s["id"]}
        assert api.get(f"/api/scenarios/{s['id']}").status_code == 404
        assert api.get("/api/scenarios").json() == []
        assert api.delete(f"/api/scenarios/{s['id']}").status_code == 404

    def test_invalid_scenarios_are_rejected_and_nothing_is_saved(self, api):
        assert api.post("/api/scenarios", json={"name": "", **DEMAND}).status_code == 422
        assert api.post("/api/scenarios", json={"name": "x" * 121, **DEMAND}).status_code == 422
        assert api.post("/api/scenarios", json=DEMAND).status_code == 422
        bad_pct = {"type": "demand_drop", "params": {"country": "DEU", "pct": 3}}
        assert api.post("/api/scenarios", json={"name": "bad", **bad_pct}).status_code == 422
        bad_country = {"type": "demand_drop", "params": {"country": "ZZZ", "pct": 0.1}}
        assert api.post("/api/scenarios", json={"name": "bad", **bad_country}).status_code == 404
        assert api.get("/api/scenarios").json() == []

    def test_compare_puts_two_scenarios_side_by_side(self, api):
        a = self.save(api, "A", DEMAND)
        b = self.save(api, "B", BAN)
        j = api.get("/api/compare", params={"a": a["id"], "b": b["id"]}).json()
        assert j["a"]["id"] == a["id"] and j["b"]["name"] == "B"
        assert j["a"]["summary"] == a["summary"] and j["b"]["band"] == b["band"]
        assert len(j["countries"]) == 44
        ca = {c["iso3"]: c["d_output"] for c in a["result"]["by_country"]}
        cb = {c["iso3"]: c["d_output"] for c in b["result"]["by_country"]}
        for row in j["countries"]:
            assert row["a_d_output"] == ca[row["iso3"]] and row["b_d_output"] == cb[row["iso3"]]
            assert row["diff"] == pytest.approx(cb[row["iso3"]] - ca[row["iso3"]])
        worst = [min(r["a_d_output"], r["b_d_output"]) for r in j["countries"]]
        assert worst == sorted(worst)

    def test_compare_unknown_or_missing_ids(self, api):
        a = self.save(api, "A")
        assert api.get("/api/compare", params={"a": a["id"], "b": 424242}).status_code == 404
        assert api.get("/api/compare", params={"a": a["id"]}).status_code == 422

    def test_csv_export_contains_header_by_country_and_top_rows(self, api):
        s = self.save(api, "csv case", BAN)
        r = api.get(f"/api/scenarios/{s['id']}/export.csv")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/csv")
        assert f"scenario-{s['id']}.csv" in r.headers["content-disposition"]
        rows = list(csv.reader(io.StringIO(r.text)))
        assert rows[0][:4] == ["scenario", "csv case", "type", "export_ban"]
        assert rows[1][0] == "world_d_output_usd_m"
        assert float(rows[1][1]) == pytest.approx(s["summary"]["d_output"])
        i = rows.index(["by_country"])
        assert rows[i + 1] == ["iso3", "name", "d_output_usd_m", "d_va_usd_m", "pct_output",
                               "upstream_usd_m", "downstream_usd_m"]
        body = []
        for row in rows[i + 2:]:
            if not row:
                break
            body.append(row)
        assert len(body) == 44
        assert sum(float(r[2]) for r in body) == pytest.approx(s["summary"]["d_output"], rel=1e-9)
        j = rows.index(["top_rows"])
        assert rows[j + 1] == ["iso3", "sector_code", "sector_name", "d_output_usd_m", "pct_output"]
        assert 0 < len([r for r in rows[j + 2:] if r]) <= 50

    def test_csv_export_neutralises_spreadsheet_formulas_in_the_name(self, api):
        s = self.save(api, "=HYPERLINK(\"http://evil\")")
        rows = list(csv.reader(io.StringIO(api.get(f"/api/scenarios/{s['id']}/export.csv").text)))
        assert rows[0][1].startswith("'=")

    def test_csv_export_of_unknown_scenario_is_404(self, api):
        assert api.get("/api/scenarios/31337/export.csv").status_code == 404


# ---------------------------------------------------------------------------- rate limit
class TestRateLimit:
    def test_default_is_30_per_minute(self, app_module):
        assert (app_module.rate_limit.limit, app_module.rate_limit.window) == (30, 60.0)

    def test_the_31st_shock_or_scenario_request_in_a_minute_gets_429(self, api):
        cheap = {"type": "demand_drop", "params": {"country": "LUX", "sectors": ["C20"], "pct": 0.1}}
        codes = []
        for k in range(30):                      # shock and scenario posts share one budget
            if k % 2:
                codes.append(api.post("/api/scenarios", json={"name": f"s{k}", **cheap}).status_code)
            else:
                codes.append(api.post("/api/shock", json=cheap).status_code)
        assert codes == [200] * 30
        r = api.post("/api/shock", json=cheap)
        assert r.status_code == 429
        assert "Rate limit" in r.json()["detail"]
        assert 1 <= int(r.headers["retry-after"]) <= 61
        assert api.post("/api/scenarios", json={"name": "late", **cheap}).status_code == 429

    def test_reads_and_other_writes_are_not_limited(self, api, app_module):
        app_module.rate_limit.hits["testclient"].extend([1e12] * 30)   # budget already spent
        assert api.post("/api/shock", json=DEMAND).status_code == 429
        assert api.get("/api/health").status_code == 200
        assert api.get("/api/scenarios").status_code == 200
        assert api.put("/api/settings", json={"phi_low": 0.25, "phi_central": 0.5, "phi_high": 1.0,
                                              "maritime_share": 0.8}).status_code == 200

    def test_limiter_window_slides_and_clients_are_independent(self, app_module, monkeypatch):
        rl = app_module.RateLimiter(limit=2, window=10.0)
        clock = [100.0]
        monkeypatch.setattr(app_module.time, "monotonic", lambda: clock[0])
        req = lambda host: SimpleNamespace(client=SimpleNamespace(host=host))  # noqa: E731
        rl(req("1.1.1.1"))
        rl(req("1.1.1.1"))
        with pytest.raises(app_module.HTTPException) as e:
            rl(req("1.1.1.1"))
        assert e.value.status_code == 429 and "Retry-After" in e.value.headers
        rl(req("2.2.2.2"))                       # another client is unaffected
        clock[0] += 10.5                         # the window has passed
        rl(req("1.1.1.1"))                       # allowed again

    def test_limiter_is_reset_between_tests(self, api, app_module):
        # the `api` fixture clears the shared limiter; a fresh test starts with a full budget
        assert sum(len(q) for q in app_module.rate_limit.hits.values()) == 0


# ---------------------------------------------------------------------------- WITS-backed endpoints
@pytest.fixture
def wits_tables(api_paths, real_model):
    """Replace the (possibly live-ingested) WITS tables in the temporary DB with known rows,
    restoring them afterwards."""
    con = sqlite3.connect(api_paths["db"])
    saved = {t: con.execute(f"SELECT * FROM {t}").fetchall()
             for t in ("wits_log", "wits_flows", "wits_totals")}
    with con:
        for t in saved:
            con.execute(f"DELETE FROM {t}")
    yield con
    with con:
        for t in saved:
            con.execute(f"DELETE FROM {t}")
            if saved[t]:
                con.executemany(f"INSERT INTO {t} VALUES ({','.join('?' * len(saved[t][0]))})", saved[t])
    con.close()


class TestWitsEndpoints:
    def test_wits_network_is_unavailable_with_200_until_ingested(self, api, wits_tables):
        r = api.get("/api/network", params={"layer": "wits"})
        assert r.status_code == 200
        j = r.json()
        assert j["status"] == "unavailable" and j["reason"]

    def test_validation_is_unavailable_until_wits_2014_exists(self, api, wits_tables):
        j = api.get("/api/validation").json()
        assert j["status"] == "unavailable" and j["reason"]

    def test_wits_network_serves_stored_flows_largest_first(self, api, wits_tables):
        con = wits_tables
        with con:
            con.execute("INSERT INTO wits_log VALUES ('NLD', 2022, 'ok', 3, NULL, 'NLD', 1.0, 't')")
            con.executemany("INSERT INTO wits_totals VALUES ('NLD', 2022, ?, ?)",
                            [("DEU", 187847.25), ("BEL", 92610.78), ("USA", 36278.81)])
        j = api.get("/api/network", params={"layer": "wits", "top": 2}).json()
        assert j["layer"] == "wits" and j["year"] == 2022 and j["label"] == "historical"
        assert [(e["source"], e["target"]) for e in j["edges"]] == [("NLD", "DEU"), ("NLD", "BEL")]
        nodes = {n["iso3"]: n for n in j["nodes"]}
        assert nodes["NLD"]["exports"] == pytest.approx(187847.25 + 92610.78 + 36278.81)
        assert api.get("/api/network", params={"layer": "wits", "year": 2001}).json()["status"] == "unavailable"
        assert api.get("/api/network", params={"layer": "wits", "product": "nope"}).status_code == 404

    def test_validation_compares_wiod_goods_flows_with_wits_totals(self, api, wits_tables, real_model):
        """Feed WITS totals that are exactly 0.9 x the WIOD goods deliveries for 12 pairs: the
        endpoint must report a median WIOD/WITS ratio of 1/0.9 and a perfect log correlation."""
        m = real_model
        goods = m.flow_matrix(np.flatnonzero(m.is_goods))
        pairs = [("DEU", "FRA"), ("FRA", "DEU"), ("USA", "CAN"), ("CAN", "USA"), ("CHN", "USA"),
                 ("USA", "CHN"), ("NLD", "BEL"), ("BEL", "NLD"), ("JPN", "KOR"), ("KOR", "JPN"),
                 ("GBR", "IRL"), ("IRL", "GBR")]
        con = wits_tables
        with con:
            for rep in {p[0] for p in pairs}:
                con.execute("INSERT INTO wits_log VALUES (?, 2014, 'ok', 1, NULL, ?, 1.0, 't')", (rep, rep))
            con.executemany("INSERT INTO wits_totals VALUES (?, 2014, ?, ?)",
                            [(a, b, 0.9 * goods[m.countries.index(a), m.countries.index(b)]) for a, b in pairs])
        j = api.get("/api/validation").json()
        assert j["status"] == "ok" and j["n_pairs"] == 12 and j["year"] == 2014
        assert j["median_ratio"] == pytest.approx(1 / 0.9, rel=1e-9)
        assert j["pearson_r_log"] == pytest.approx(1.0, abs=1e-9)
        assert j["wiod_total_usd_m"] == pytest.approx(j["wits_total_usd_m"] / 0.9, rel=1e-9)
        assert j["label"] == "historical" and j["scope"]["wits"] and j["caveats"]

    def test_validation_needs_at_least_three_comparable_pairs(self, api, wits_tables):
        con = wits_tables
        with con:
            con.execute("INSERT INTO wits_log VALUES ('DEU', 2014, 'ok', 1, NULL, 'DEU', 1.0, 't')")
            con.execute("INSERT INTO wits_totals VALUES ('DEU', 2014, 'FRA', 100.0)")
        j = api.get("/api/validation").json()
        assert j["status"] == "unavailable" and "comparable pairs" in j["reason"]

    def test_ingest_status_has_the_documented_fields(self, api):
        j = api.get("/api/ingest/status").json()
        assert set(j) >= {"status", "done", "total", "years", "errors", "pause_s"}
        assert j["pause_s"] == 1.0
        assert j["total"] == 43 * len(j["years"])      # 43 reporters (ROW is excluded) per configured year
