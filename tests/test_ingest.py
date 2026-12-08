"""Ingestion: WITS SDMX-JSON parsing (against a trimmed copy of a real response), the WIOD
byte-range zip download logic (against a zip built in the test), PortWatch / World Bank storage,
and live-endpoint checks marked `network`.

tests/fixtures/wits_nld_2022_trimmed.json is a real response from
https://wits.worldbank.org/API/V1/SDMX/V21/datasource/tradestats-trade/reporter/nld/year/2022/partner/all/product/all/indicator/XPRT-TRD-VL?format=JSON
(retrieved 2026-12-07). The full `structure` block (241 partners, 29 product groups) is kept;
only the `series` were cut down from 6,304 to 33: partners DEU, BEL, USA, ROM, ZAR, TMP, SER
(country partners, four of them under legacy WITS codes), WLD (world total) and EAS, UNS, BUN
(aggregates), each for product groups Total, 84-85_MachElec and 27-27_Fuels.
Raw values are US$ thousand.
"""
from __future__ import annotations

import copy
import io
import json
import os
import re
import sqlite3
import zipfile

import httpx
import numpy as np
import pytest

from backend import db, ingest

from conftest import FIXTURES


@pytest.fixture(scope="module")
def payload() -> dict:
    return json.loads((FIXTURES / "wits_nld_2022_trimmed.json").read_text())


@pytest.fixture
def fresh(payload) -> dict:
    return copy.deepcopy(payload)


def keyed(rows):
    return {tuple(r[:-1]) if len(r) > 2 else r[0]: r[-1] for r in rows}


# ======================================================================= WITS parser
class TestParseWits:
    def test_fixture_is_structurally_faithful(self, payload):
        dims = payload["structure"]["dimensions"]["series"]
        assert [d["id"] for d in dims] == ["FREQ", "REPORTER", "PARTNER", "PRODUCTCODE", "INDICATOR"]
        assert len(dims[2]["values"]) == 241 and len(dims[3]["values"]) == 29
        assert len(payload["dataSets"][0]["series"]) == 33

    def test_unit_conversion_us_dollar_thousand_to_million(self, payload):
        # raw DEU/Total = 187,847,251.856731 US$ thousand = 187,847.251856731 US$ million
        flows, totals, world, *_ = ingest.parse_wits(payload, "NLD")
        t = keyed(totals)
        assert t["DEU"] == pytest.approx(187_847.251856731, rel=1e-12)
        assert t["BEL"] == pytest.approx(92_610.775515528, rel=1e-12)
        assert t["USA"] == pytest.approx(36_278.811025331, rel=1e-12)
        f = keyed(flows)
        assert f[("DEU", "84-85_MachElec")] == pytest.approx(27_466.891068023, rel=1e-12)
        assert f[("DEU", "27-27_Fuels")] == pytest.approx(60_308.142050297, rel=1e-12)
        assert world == pytest.approx(768_259.269680812, rel=1e-12)

    def test_conversion_is_exactly_divide_by_1000_for_every_kept_value(self, payload):
        # independent decode of the raw payload: key "f:r:partner:product:i" -> raw value
        dims = payload["structure"]["dimensions"]["series"]
        partners = [v["id"] for v in dims[2]["values"]]
        products = [v["id"] for v in dims[3]["values"]]
        raw = {}
        for key, s in payload["dataSets"][0]["series"].items():
            i = key.split(":")
            raw[(partners[int(i[2])], products[int(i[3])])] = s["observations"]["0"][0]
        flows, totals, world, *_ = ingest.parse_wits(payload, "NLD")
        for p, v in totals:
            raw_p = {"ROU": "ROM", "COD": "ZAR", "TLS": "TMP", "SRB": "SER"}.get(p, p)
            assert v * 1000 == pytest.approx(raw[(raw_p, "Total")], rel=1e-12)
        for p, prod, v in flows:
            raw_p = {"ROU": "ROM", "COD": "ZAR", "TLS": "TMP", "SRB": "SER"}.get(p, p)
            assert v * 1000 == pytest.approx(raw[(raw_p, prod)], rel=1e-12)

    def test_legacy_partner_codes_are_aliased_to_iso3(self, payload):
        _, totals, *_ = ingest.parse_wits(payload, "NLD")
        t = keyed(totals)
        # ROM (Romania) -> ROU, ZAR (Congo Dem. Rep.) -> COD, TMP (East Timor) -> TLS, SER (Serbia) -> SRB
        assert t["ROU"] == pytest.approx(4_054.225827302, rel=1e-12)
        assert t["COD"] == pytest.approx(163.022861728, rel=1e-12)
        assert t["TLS"] == pytest.approx(2.282420776, rel=1e-12)
        assert t["SRB"] == pytest.approx(978.335013985, rel=1e-12)
        assert not ({"ROM", "ZAR", "TMP", "SER"} & set(t))

    def test_aggregates_and_world_are_dropped_from_flows_and_totals(self, payload):
        flows, totals, *_ = ingest.parse_wits(payload, "NLD")
        seen = {p for p, _ in totals} | {p for p, _, _ in flows}
        assert seen == {"DEU", "BEL", "USA", "ROU", "COD", "TLS", "SRB"}
        assert not (seen & ingest.WITS_AGGREGATES)
        assert "WLD" not in seen

    def test_world_total_is_kept_separately_and_only_for_product_total(self, payload):
        _, _, world, *_ = ingest.parse_wits(payload, "NLD")
        assert world == pytest.approx(768_259.269680812)
        # without the WLD/Total series there is no world number
        fresh = copy.deepcopy(payload)
        dims = fresh["structure"]["dimensions"]["series"]
        partners = [v["id"] for v in dims[2]["values"]]
        products = [v["id"] for v in dims[3]["values"]]
        fresh["dataSets"][0]["series"] = {
            k: s for k, s in fresh["dataSets"][0]["series"].items()
            if not (partners[int(k.split(":")[2])] == "WLD" and products[int(k.split(":")[3])] == "Total")}
        assert ingest.parse_wits(fresh, "NLD")[2] is None

    def test_total_goes_to_totals_and_other_groups_to_flows(self, payload):
        flows, totals, *_ = ingest.parse_wits(payload, "NLD")
        assert len(totals) == 7 and len(flows) == 14
        assert {prod for _, prod, _ in flows} == {"84-85_MachElec", "27-27_Fuels"}
        assert all(isinstance(v, float) and v > 0 for *_, v in flows + totals)

    def test_reporter_itself_is_never_its_own_partner(self, payload):
        flows, totals, *_ = ingest.parse_wits(payload, "DEU")
        assert "DEU" not in {p for p, _ in totals} | {p for p, _, _ in flows}
        assert len(totals) == 6

    def test_reporter_matching_an_alias_target_skips_that_legacy_partner(self, payload):
        # reporter ROU: WITS partner "ROM" is the same country and must not appear
        _, totals, *_ = ingest.parse_wits(payload, "ROU")
        assert "ROU" not in {p for p, _ in totals}

    def test_null_and_missing_observations_are_skipped(self, fresh):
        dims = fresh["structure"]["dimensions"]["series"]
        partners = [v["id"] for v in dims[2]["values"]]
        products = [v["id"] for v in dims[3]["values"]]
        series = fresh["dataSets"][0]["series"]

        def key_of(partner, product):
            return next(k for k in series if partners[int(k.split(":")[2])] == partner
                        and products[int(k.split(":")[3])] == product)

        series[key_of("DEU", "Total")]["observations"] = {"0": [None, 0]}   # null value
        series[key_of("BEL", "Total")]["observations"] = {}                 # empty observation set
        del series[key_of("USA", "Total")]["observations"]                  # no observation key at all
        flows, totals, *_ = ingest.parse_wits(fresh, "NLD")
        assert sorted(p for p, _ in totals) == ["COD", "ROU", "SRB", "TLS"]
        assert len(flows) == 14                                            # product-group rows untouched

    def test_returns_full_dimension_lists_for_name_tables(self, payload):
        *_, products, partners = ingest.parse_wits(payload, "NLD")
        assert len(products) == 29 and ("Total", "All Products") in products
        assert len(partners) == 241 and ("DEU", "Germany") in partners

    def test_payload_without_partner_dimension_is_an_error(self, fresh):
        fresh["structure"]["dimensions"]["series"] = [d for d in fresh["structure"]["dimensions"]["series"]
                                                      if d["id"] != "PARTNER"]
        with pytest.raises(ValueError):
            ingest.parse_wits(fresh, "NLD")


# ======================================================================= WITS fetch -> database
class TestWitsFetchOne:
    def client(self, handler):
        return httpx.Client(transport=httpx.MockTransport(handler))

    def test_successful_response_is_stored_in_million_and_logged(self, temp_db, payload):
        seen = []

        def handler(req):
            seen.append(str(req.url))
            return httpx.Response(200, json=payload)

        ing = ingest.WitsIngestor(["NLD"])
        ing._fetch_one(temp_db, self.client(handler), "NLD", 2022)
        assert seen == [ingest.WITS_URL.format(rep="NLD", year=2022)]
        log = temp_db.execute("SELECT * FROM wits_log").fetchall()
        assert len(log) == 1 and log[0]["status"] == "ok" and log[0]["n_rows"] == 21
        assert log[0]["world_total_musd"] == pytest.approx(768_259.269680812)
        tot = {r["partner"]: r["value_musd"] for r in temp_db.execute("SELECT partner, value_musd FROM wits_totals")}
        assert tot["DEU"] == pytest.approx(187_847.251856731) and tot["ROU"] == pytest.approx(4_054.225827302)
        assert temp_db.execute("SELECT COUNT(*) FROM wits_flows").fetchone()[0] == 14
        partners = {r["iso3"] for r in temp_db.execute("SELECT iso3 FROM wits_partners")}
        assert "ROU" in partners and "ROM" not in partners and not (partners & ingest.WITS_AGGREGATES)

    def test_reporter_rou_is_requested_under_the_wits_code_rom(self, temp_db, payload):
        seen = []
        ing = ingest.WitsIngestor(["ROU"])
        ing._fetch_one(temp_db, self.client(lambda r: (seen.append(str(r.url)), httpx.Response(200, json=payload))[1]),
                       "ROU", 2022)
        assert "/reporter/ROM/" in seen[0]
        assert temp_db.execute("SELECT wits_code FROM wits_log").fetchone()[0] == "ROM"

    def test_refetch_replaces_rather_than_duplicates(self, temp_db, payload):
        ing = ingest.WitsIngestor(["NLD"])
        c = self.client(lambda r: httpx.Response(200, json=payload))
        ing._fetch_one(temp_db, c, "NLD", 2022)
        ing._fetch_one(temp_db, c, "NLD", 2022)
        assert temp_db.execute("SELECT COUNT(*) FROM wits_totals").fetchone()[0] == 7
        assert temp_db.execute("SELECT COUNT(*) FROM wits_log").fetchone()[0] == 1

    @pytest.mark.parametrize("response, needle", [
        (httpx.Response(500, text="boom"), "HTTP 500"),
        (httpx.Response(200, text="<html>not json</html>"), "non-JSON"),
        (httpx.Response(200, json={"header": {}, "dataSets": [{"series": {}}],
                                   "structure": {"dimensions": {"series": [
                                       {"id": "PARTNER", "values": []}, {"id": "PRODUCTCODE", "values": []}]}}}),
         "no usable series"),
    ], ids=["http-500", "html-body", "empty-series"])
    def test_failures_are_recorded_per_reporter_and_never_raise(self, temp_db, response, needle):
        ing = ingest.WitsIngestor(["NLD"])
        ing._fetch_one(temp_db, self.client(lambda r: response), "NLD", 2022)
        row = temp_db.execute("SELECT status, error FROM wits_log").fetchone()
        assert row["status"] == "error" and needle in row["error"]
        assert temp_db.execute("SELECT COUNT(*) FROM wits_totals").fetchone()[0] == 0

    def test_an_error_does_not_overwrite_previously_stored_good_rows_status_until_it_replaces_them(self, temp_db, payload):
        ing = ingest.WitsIngestor(["NLD"])
        ing._fetch_one(temp_db, self.client(lambda r: httpx.Response(200, json=payload)), "NLD", 2022)
        ing._fetch_one(temp_db, self.client(lambda r: httpx.Response(503, text="down")), "NLD", 2022)
        assert temp_db.execute("SELECT status FROM wits_log").fetchone()[0] == "error"
        assert temp_db.execute("SELECT COUNT(*) FROM wits_totals").fetchone()[0] == 7   # data kept


class TestWitsIngestorConfig:
    def test_configured_years_parses_and_filters(self, monkeypatch):
        monkeypatch.setenv("WITS_YEARS", "2014, 2022 ,abc,1500,2101,2019")
        assert ingest.WitsIngestor.configured_years() == [2014, 2022, 2019]

    @pytest.mark.parametrize("raw", ["", "abc", "1500"])
    def test_configured_years_falls_back_to_default(self, monkeypatch, raw):
        monkeypatch.setenv("WITS_YEARS", raw)
        assert ingest.WitsIngestor.configured_years() == [2014, 2022]

    def test_rest_of_world_is_never_a_reporter(self):
        assert ingest.WitsIngestor(["NLD", "ROW", "DEU"]).reporters == ["NLD", "DEU"]

    def test_not_running_until_started(self):
        assert ingest.WitsIngestor(["NLD"]).running() is False


# ======================================================================= WIOD byte-range zip logic
def build_zip(extra: bytes = b"", filename: str = "WIOT2014_October16_ROW.RData", payload_len: int = 1_500_000):
    """A zip with three deflated members. Returns (zip_bytes, target ZipInfo, original payload)."""
    rng = np.random.default_rng(1)
    target = rng.bytes(payload_len)                 # incompressible, so the stream spans several 1 MiB chunks
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("before.txt", b"x" * 5000)
        zi = zipfile.ZipInfo(filename)
        zi.compress_type = zipfile.ZIP_DEFLATED
        zi.extra = extra
        z.writestr(zi, target)
        z.writestr("after.txt", b"y" * 5000)
    data = buf.getvalue()
    info = zipfile.ZipFile(io.BytesIO(data)).getinfo(filename)
    return data, info, target


def range_server(data: bytes, log: list, ignore_range: bool = False):
    def handler(request: httpx.Request) -> httpx.Response:
        rng = request.headers.get("range")
        log.append(rng)
        if ignore_range or not rng:
            return httpx.Response(200, content=data)
        m = re.fullmatch(r"bytes=(\d+)-(\d+)", rng)
        a, b = int(m[1]), int(m[2])
        return httpx.Response(206, content=data[a:b + 1])
    return handler


@pytest.fixture
def patch_http(monkeypatch):
    def apply(handler, header_offset, compressed_size):
        monkeypatch.setattr(ingest, "_client", lambda timeout=60.0: httpx.Client(
            transport=httpx.MockTransport(handler), follow_redirects=True))
        monkeypatch.setattr(ingest, "WIOD_HEADER_OFFSET", header_offset)
        monkeypatch.setattr(ingest, "WIOD_COMPRESSED_SIZE", compressed_size)
    return apply


class TestWiodByteRangeDownload:
    @pytest.mark.parametrize("extra", [b"", b"UT\x05\x00\x01\x00\x00\x00\x00" + b"\xaa\xbb\x07\x00" + b"\x00" * 7],
                             ids=["no-extra-field", "20-byte-extra-field"])
    def test_pulls_one_member_by_range_and_inflates_raw_deflate(self, tmp_path, patch_http, extra):
        data, info, original = build_zip(extra=extra)
        requests: list = []
        patch_http(range_server(data, requests), info.header_offset, info.compress_size)
        dest = tmp_path / "raw" / "member.RData"
        messages: list = []
        ingest.download_wiod_member(dest, log=messages.append)
        assert dest.read_bytes() == original
        assert not dest.with_suffix(".part").exists()
        # request 1: exactly the 30-byte fixed local header; request 2: data start .. data end
        name_len, extra_len = len(info.filename.encode()), len(extra)
        start = info.header_offset + 30 + name_len + extra_len
        assert requests[0] == f"bytes={info.header_offset}-{info.header_offset + 29}"
        assert requests[1] == f"bytes={start}-{start + info.compress_size - 1}"
        assert len(requests) == 2
        assert any("downloading bytes" in m for m in messages)

    def test_range_arithmetic_matches_the_zip_structure_zipfile_reports(self):
        data, info, _ = build_zip(extra=b"\xaa\xbb\x00\x00")
        hdr = data[info.header_offset:info.header_offset + 30]
        assert hdr[:4] == b"PK\x03\x04"
        name_len = int.from_bytes(hdr[26:28], "little")
        extra_len = int.from_bytes(hdr[28:30], "little")
        assert (name_len, extra_len) == (len(info.filename), 4)
        start = info.header_offset + 30 + name_len + extra_len
        import zlib
        assert zlib.decompressobj(-15).decompress(data[start:start + info.compress_size]) == zipfile.ZipFile(
            io.BytesIO(data)).read(info.filename)

    def test_server_ignoring_range_header_is_detected(self, tmp_path, patch_http):
        data, info, _ = build_zip()
        patch_http(range_server(data, [], ignore_range=True), info.header_offset, info.compress_size)
        with pytest.raises(RuntimeError, match="unexpected local-header response"):
            ingest.download_wiod_member(tmp_path / "m.RData", log=lambda *_: None)
        assert not (tmp_path / "m.RData").exists()

    def test_offset_that_does_not_point_at_a_zip_local_header_is_detected(self, tmp_path, patch_http):
        data, info, _ = build_zip()
        patch_http(range_server(data, []), info.header_offset + 7, info.compress_size)
        with pytest.raises(RuntimeError, match="unexpected local-header response"):
            ingest.download_wiod_member(tmp_path / "m.RData", log=lambda *_: None)

    def test_short_download_is_rejected_and_leaves_no_files(self, tmp_path, patch_http):
        # claim more compressed bytes than the server can supply (member is the last in this zip)
        rng = np.random.default_rng(2)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("only.RData", rng.bytes(200_000))
        data = buf.getvalue()
        info = zipfile.ZipFile(io.BytesIO(data)).getinfo("only.RData")
        truncated = data[:info.header_offset + 30 + len(info.filename) + info.compress_size - 1000]
        patch_http(range_server(truncated, []), info.header_offset, info.compress_size)
        dest = tmp_path / "m.RData"
        with pytest.raises(RuntimeError, match="short download"):
            ingest.download_wiod_member(dest, log=lambda *_: None)
        assert not dest.exists() and not dest.with_suffix(".part").exists()

    def test_range_request_failure_status_is_reported(self, tmp_path, patch_http):
        data, info, _ = build_zip()
        calls = []

        def handler(req):
            calls.append(req.headers["range"])
            if len(calls) == 1:
                return range_server(data, [])(req)
            return httpx.Response(416, text="bad range")

        patch_http(handler, info.header_offset, info.compress_size)
        with pytest.raises(RuntimeError, match="range request failed: HTTP 416"):
            ingest.download_wiod_member(tmp_path / "m.RData", log=lambda *_: None)

    def test_real_constants_describe_a_plausible_member(self):
        assert ingest.WIOD_URL.startswith("https://dataverse.nl/")
        assert 0 < ingest.WIOD_COMPRESSED_SIZE < 50_000_000          # ~42.9 MB member, not the 642 MB zip
        assert ingest.WIOD_HEADER_OFFSET < 642_000_000


# ======================================================================= PortWatch / World Bank storage
def arc_feature(pid, name="Port", iso="NLD", lat=51.9, lon=4.1, imp=10.0, exp=20.0, vessels=100, locode="NLRTM"):
    return {"attributes": {"portid": pid, "portname": name, "ISO3": iso, "country": "Netherlands", "lat": lat,
                           "lon": lon, "share_country_maritime_import": imp, "share_country_maritime_export": exp,
                           "vessel_count_total": vessels, "LOCODE": locode}}


class TestPortWatchStorage:
    def patch(self, monkeypatch, handler):
        monkeypatch.setattr(ingest, "_client", lambda timeout=60.0: httpx.Client(transport=httpx.MockTransport(handler)))

    def test_pages_are_followed_and_rows_without_coordinates_dropped(self, temp_db, monkeypatch):
        offsets = []

        def handler(req):
            off = int(req.url.params["resultOffset"])
            offsets.append(off)
            if off == 0:
                return httpx.Response(200, json={"features": [arc_feature("p1"), arc_feature("p2", lat=None)],
                                                 "exceededTransferLimit": True})
            return httpx.Response(200, json={"features": [arc_feature("p3", name="Third")]})

        self.patch(monkeypatch, handler)
        ingest.fetch_ports(temp_db, log=lambda *_: None, force=True)
        assert offsets == [0, 2]
        rows = temp_db.execute("SELECT id, name, share_import, share_export FROM ports ORDER BY id").fetchall()
        assert [r["id"] for r in rows] == ["p1", "p3"]
        assert (rows[0]["share_import"], rows[0]["share_export"]) == (10.0, 20.0)
        layer = db.get_layer(temp_db, "ports")
        assert layer["status"] == "ok" and layer["count"] == 2 and layer["retrieved"].endswith("Z")

    def test_fresh_layer_is_not_refetched(self, temp_db, monkeypatch):
        db.set_layer(temp_db, "ports", "ok", None, ingest.now_iso(), 5)
        calls = []
        self.patch(monkeypatch, lambda r: calls.append(r) or httpx.Response(500))
        ingest.fetch_ports(temp_db, log=lambda *_: None)
        assert calls == []

    def test_failure_with_nothing_stored_marks_layer_unavailable(self, temp_db, monkeypatch):
        self.patch(monkeypatch, lambda r: httpx.Response(500, text="down"))
        ingest.fetch_ports(temp_db, log=lambda *_: None, force=True)
        layer = db.get_layer(temp_db, "ports")
        assert layer["status"] == "unavailable" and "500" in layer["reason"] and layer["count"] == 0

    def test_failure_keeps_the_stored_copy_and_says_so(self, temp_db, monkeypatch):
        with temp_db:
            temp_db.execute("INSERT INTO ports(id, name, iso3, lat, lon) VALUES ('old', 'Old', 'NLD', 1, 2)")
        db.set_layer(temp_db, "ports", "ok", None, "2020-01-01T00:00:00Z", 1)
        self.patch(monkeypatch, lambda r: httpx.Response(200, json={"error": {"code": 400}}))
        ingest.fetch_ports(temp_db, log=lambda *_: None, force=True)
        layer = db.get_layer(temp_db, "ports")
        assert layer["status"] == "ok" and "refresh failed" in layer["reason"]
        assert layer["retrieved"] == "2020-01-01T00:00:00Z"
        assert temp_db.execute("SELECT COUNT(*) FROM ports").fetchone()[0] == 1


class TestWorldBankStorage:
    def test_taiwan_supplement_and_aggregate_flag(self, temp_db, monkeypatch):
        recs = [
            {"id": "NLD", "name": "Netherlands", "region": {"value": "Europe & Central Asia "},
             "capitalCity": "Amsterdam", "latitude": "52.3740", "longitude": "4.8897"},
            {"id": "WLD", "name": "World", "region": {"value": "Aggregates"}, "capitalCity": "",
             "latitude": "", "longitude": ""},
        ]

        def handler(req):
            return httpx.Response(200, json=[{"page": 1, "pages": 1, "per_page": 400, "total": 2}, recs])

        monkeypatch.setattr(ingest, "_client", lambda timeout=60.0: httpx.Client(transport=httpx.MockTransport(handler)))
        ingest.fetch_countries(temp_db, log=lambda *_: None, force=True)
        rows = {r["iso3"]: r for r in temp_db.execute("SELECT * FROM countries")}
        assert set(rows) == {"NLD", "WLD", "TWN"}
        assert rows["WLD"]["is_aggregate"] == 1 and rows["NLD"]["is_aggregate"] == 0
        assert rows["NLD"]["lat"] == pytest.approx(52.374) and rows["WLD"]["lat"] is None
        assert rows["NLD"]["region"] == "Europe & Central Asia"
        assert rows["TWN"]["lat"] == pytest.approx(25.033)


# ======================================================================= live endpoints
@pytest.mark.network
class TestLiveEndpoints:
    LIMIT = 45  # seconds for the whole request; a slow live service skips the test instead of hanging the suite

    def get(self, url, **kw):
        import threading
        box = {}

        def fetch():
            try:
                with ingest._client(20) as c:
                    box["r"] = c.get(url, **kw)
            except Exception as e:  # reported below, on the test's own thread
                box["e"] = e

        t = threading.Thread(target=fetch, daemon=True)
        t.start()
        t.join(self.LIMIT)
        if t.is_alive():
            pytest.skip(f"live service did not answer within {self.LIMIT}s")
        e = box.get("e")
        if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
            pytest.skip(f"offline: {type(e).__name__}")
        if e:
            raise e
        return box["r"]

    def test_wits_one_reporter_partner_pair(self, wits_online):
        url = ingest.WITS_URL.format(rep="nld", year=2022).replace("partner/all/product/all",
                                                                   "partner/deu/product/Total")
        r = self.get(url)
        assert r.status_code == 200, r.text[:200]
        payload = r.json()
        assert set(payload) >= {"header", "dataSets", "structure"}
        ids = [d["id"] for d in payload["structure"]["dimensions"]["series"]]
        assert ids == ["FREQ", "REPORTER", "PARTNER", "PRODUCTCODE", "INDICATOR"]
        flows, totals, world, products, partners = ingest.parse_wits(payload, "NLD")
        assert flows == [] and world is None
        assert [p for p, _ in totals] == ["DEU"]
        # Dutch exports to Germany in 2022 were roughly US$ 190 billion = 190,000 million
        assert 100_000 < totals[0][1] < 400_000
        assert ("Total", "All Products") in products and ("DEU", "Germany") in partners

    def test_live_response_matches_the_fixtures_structure(self, wits_online):
        fixture = json.loads((FIXTURES / "wits_nld_2022_trimmed.json").read_text())
        url = ingest.WITS_URL.format(rep="nld", year=2022).replace("partner/all/product/all",
                                                                   "partner/deu/product/Total")
        live = self.get(url).json()
        assert [d["id"] for d in live["structure"]["dimensions"]["series"]] == \
               [d["id"] for d in fixture["structure"]["dimensions"]["series"]]
        # same value as in the fixture (WITS revises rarely; tolerate small revisions)
        _, t_live, *_ = ingest.parse_wits(live, "NLD")
        _, t_fix, *_ = ingest.parse_wits(fixture, "NLD")
        assert dict(t_live)["DEU"] == pytest.approx(dict(t_fix)["DEU"], rel=0.02)

    def test_portwatch_returns_two_ports_with_the_fields_fetch_ports_reads(self, portwatch_online):
        r = self.get(ingest.PORTS_URL, params={"where": "1=1", "outFields": "*", "returnGeometry": "false",
                                               "f": "json", "resultRecordCount": 2})
        assert r.status_code == 200, r.text[:200]
        j = r.json()
        assert "error" not in j, j.get("error")
        feats = j["features"]
        assert len(feats) == 2
        for f in feats:
            a = f["attributes"]
            for key in ("portid", "portname", "ISO3", "country", "lat", "lon", "LOCODE",
                        "share_country_maritime_import", "share_country_maritime_export", "vessel_count_total"):
                assert key in a, f"PortWatch attribute {key!r} missing"
            assert isinstance(a["portid"], str) and a["portid"]
            assert -90 <= a["lat"] <= 90 and -180 <= a["lon"] <= 180
            assert re.fullmatch(r"[A-Z]{3}", a["ISO3"])
