"""Regression tests for the defects found in the pre-commit code review (2026-12-07)."""
from __future__ import annotations

ROTTERDAM = {"type": "port_closure", "params": {"port_id": "port1114", "days": 30, "direction": "both"}}
TAIWAN = {"type": "export_ban", "params": {"exporter": "TWN", "sectors": ["C26"], "destinations": "all", "pct": 0.5}}


def test_port_closure_upstream_is_labelled_estimated(api):
    # Upstream scales with the estimated maritime share, so it must not be labelled historical.
    labels = api.post("/api/shock", json=ROTTERDAM).json()["labels"]
    assert labels["upstream"].startswith("estimated")


def test_export_ban_upstream_stays_historical(api):
    labels = api.post("/api/shock", json=TAIWAN).json()["labels"]
    assert labels["upstream"].startswith("historical")


def test_validation_response_uses_the_key_the_frontend_reads(api):
    body = api.get("/api/validation").json()
    if body.get("status") == "ok":
        assert "largest_log_gaps" in body
    src = open("frontend/js/views/data.js").read()
    assert "largest_log_gaps" in src and "v.largest_gaps" not in src


def test_csv_export_carries_labels_band_and_assumptions(api):
    sid = api.post("/api/scenarios", json={"name": "csv labels", **ROTTERDAM}).json()["id"]
    text = api.get(f"/api/scenarios/{sid}/export.csv").text
    assert "band_low_usd_m" in text and "data_labels" in text and "assumptions" in text
    assert "downstream,estimated" in text
    assert "not a forecast" in text


def test_whitespace_only_scenario_name_is_rejected(api):
    r = api.post("/api/scenarios", json={"name": "   ", **TAIWAN})
    assert r.status_code == 422


def test_scenario_name_is_stored_stripped(api):
    r = api.post("/api/scenarios", json={"name": "  padded  ", **TAIWAN})
    assert r.status_code == 200 and r.json()["name"] == "padded"


def test_oversized_scenario_id_is_a_client_error_not_500(api):
    big = "99999999999999999999"
    assert api.get(f"/api/scenarios/{big}").status_code == 422
    assert api.get(f"/api/scenarios/{big}/export.csv").status_code == 422
    assert api.get(f"/api/compare?a={big}&b=1").status_code == 422


def test_null_byte_path_is_404_not_500(api):
    assert api.get("/%00").status_code == 404


def test_csv_guard_covers_tab_and_carriage_return(app_module):
    assert app_module._csv_safe("\t=1+1") == "'\t=1+1"
    assert app_module._csv_safe("\r=1+1") == "'\r=1+1"
    assert app_module._csv_safe("plain") == "plain"


def test_upstream_figure_follows_the_result_label():
    """A port closure's upstream loss is an estimate; the result view must not hard-code the measured style."""
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "frontend/js/views/result.js").read_text()
    assert "kind: 'historical'" not in src
    assert src.count("labelFor(res, 'upstream')") >= 3
