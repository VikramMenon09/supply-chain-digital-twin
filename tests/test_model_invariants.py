"""Conservation laws and invariants of backend/model.py.

Run on three synthetic models and on the real WIOD 2014 table (those cases carry the `real`
marker and are skipped, not failed, when data/processed/wiod2014.npz is missing).
"""
from __future__ import annotations

import numpy as np
import pytest

from backend.model import IOModel


def dense_A(m: IOModel) -> np.ndarray:
    """Independent technical coefficients (built from Z and x only, not from m.A)."""
    x = m.x
    A = np.zeros_like(m.Z)
    nz = x > 0
    A[:, nz] = m.Z[:, nz] / x[nz]
    return A


def pick_country(m: IOModel) -> str:
    return m.countries[1] if "CHN" not in m.countries else "CHN"


# ------------------------------------------------------------------------ Leontief
def test_leontief_residual_is_below_1e_6(any_model):
    m = any_model
    # the model's own stored residual ...
    assert m.residual < 1e-6
    # ... and the same quantity recomputed independently with a dense solve
    A = dense_A(m)
    x_hat = np.linalg.solve(np.eye(m.n) - A, m.F.sum(axis=1))
    assert np.max(np.abs(m.x - x_hat)) / m.x.sum() < 1e-6


def test_real_table_has_the_documented_shape(real_model):
    assert (real_model.C, real_model.S, real_model.n) == (44, 56, 2464)
    assert real_model.countries[-1] == "ROW" and "NLD" in real_model.countries


# ------------------------------------------------------------------------ zero and linear
def test_zero_percent_demand_drop_changes_nothing(any_model):
    res = any_model.demand_drop(pick_country(any_model), "all", 0.0)
    assert res["summary"] == {"d_output": 0.0, "d_va": 0.0, "pct_world_output": 0.0}
    assert all(r["d_output"] == 0.0 for r in res["by_country"])
    assert res["top_rows"] == [] and res["edges"] == []


def test_zero_percent_export_ban_changes_nothing(any_model):
    m = any_model
    exporter = pick_country(m)
    res = m.export_ban(exporter, "all", "all", 0.0)
    assert abs(res["summary"]["d_output"]) < 1e-6
    assert max(abs(r["d_output"]) for r in res["by_country"]) < 1e-6
    assert res["band"]["low"] == pytest.approx(0.0, abs=1e-6)
    assert res["band"]["high"] == pytest.approx(0.0, abs=1e-6)


def test_demand_drop_is_linear_in_pct(any_model):
    m = any_model
    c = pick_country(m)
    r10 = m.demand_drop(c, "all", 0.10)
    r20 = m.demand_drop(c, "all", 0.20)
    assert r20["summary"]["d_output"] == pytest.approx(2 * r10["summary"]["d_output"], rel=1e-9)
    assert r20["summary"]["d_va"] == pytest.approx(2 * r10["summary"]["d_va"], rel=1e-9)
    a = {r["iso3"]: r["d_output"] for r in r10["by_country"]}
    b = {r["iso3"]: r["d_output"] for r in r20["by_country"]}
    scale = max(abs(v) for v in b.values())
    for iso in a:
        assert b[iso] == pytest.approx(2 * a[iso], rel=1e-9, abs=1e-9 * scale)


def test_demand_drop_is_additive_over_sector_subsets(any_model):
    # dropping sectors {first} and {rest} separately adds up to dropping all of them
    m = any_model
    c = pick_country(m)
    first, rest = m.sectors[:1], m.sectors[1:]
    whole = m.demand_drop(c, "all", 0.3)["summary"]["d_output"]
    parts = m.demand_drop(c, first, 0.3)["summary"]["d_output"] + m.demand_drop(c, rest, 0.3)["summary"]["d_output"]
    assert parts == pytest.approx(whole, rel=1e-9)


# ------------------------------------------------------------------------ total collapse
def test_full_demand_drop_everywhere_takes_world_output_to_zero(any_model):
    """Summing a 100 % demand drop of every economy's final demand removes the whole final
    demand vector f, so dx = -(I-A)^-1 f = -x and output of every economy ends up at zero."""
    m = any_model
    x_c = m.x.reshape(m.C, m.S).sum(axis=1)
    dx_c = np.zeros(m.C)
    idx = {c: i for i, c in enumerate(m.countries)}
    for c in m.countries:
        for r in m.demand_drop(c, "all", 1.0)["by_country"]:
            dx_c[idx[r["iso3"]]] += r["d_output"]
    remaining = x_c + dx_c
    assert abs(remaining.sum()) / x_c.sum() < 1e-6          # world output -> 0
    assert np.max(np.abs(remaining)) / x_c.sum() < 1e-6      # and each economy's output -> 0


def test_full_demand_drop_single_economy_cannot_exceed_world_output(any_model):
    m = any_model
    res = m.demand_drop(pick_country(m), "all", 1.0)
    assert -m.x.sum() <= res["summary"]["d_output"] <= 0


# ------------------------------------------------------------------------ nobody gains
def test_no_economy_gains_output_from_a_demand_drop(any_model):
    m = any_model
    tol = 1e-9 * m.x.sum()
    for c in {m.countries[0], pick_country(m), m.countries[-1]}:
        res = m.demand_drop(c, "all", 0.5)
        assert max(r["d_output"] for r in res["by_country"]) <= tol
        assert max(r["d_output"] for r in res["by_sector"]) <= tol
        assert max((r["d_output"] for r in res["top_rows"]), default=0.0) <= tol
        assert max(r["d_va"] for r in res["by_country"]) <= tol


# ------------------------------------------------------------------------ export ban
def test_export_ban_destinations_including_exporter_equal_those_without(any_model):
    m = any_model
    e = pick_country(m)
    others = [c for c in m.countries if c != e][:3]
    a = m.export_ban(e, "all", others, 0.4)
    b = m.export_ban(e, "all", others + [e], 0.4)
    assert a["summary"] == pytest.approx(b["summary"], rel=1e-12)
    assert a["band"] == pytest.approx(b["band"], rel=1e-12)


def test_export_ban_cut_leaves_exporters_own_deliveries_alone(any_model):
    from backend.model import Cut
    m = any_model
    e = m.country_index(pick_country(m))
    rows = m.rows(e, np.arange(m.S))
    cut = Cut(rows, np.arange(m.C), 0.5)               # destinations include the exporter itself
    r = m.eval_cuts([cut])
    own_cols = m.cols_of(e)
    assert not r["d_lost"][own_cols].any()             # none of the exporter's own purchases lost
    assert r["dflow"][e, e] == 0.0
    # and the result equals the cut that omits the exporter from the destination list
    others = np.array([i for i in range(m.C) if i != e])
    r2 = m.eval_cuts([Cut(rows, others, 0.5)])
    assert r["dx_up"] == pytest.approx(r2["dx_up"], rel=1e-9, abs=1e-9)


def test_export_ban_to_self_only_is_rejected(any_model):
    m = any_model
    with pytest.raises(ValueError):
        m.export_ban(pick_country(m), "all", [pick_country(m)], 0.5)


def test_export_ban_never_helps_the_world_when_final_demand_is_nonnegative(m2x2, m3x2):
    # (the real table has negative final-demand cells (inventories), so only the synthetic ones)
    for m in (m2x2, m3x2):
        for pct in (0.1, 0.5, 1.0):
            res = m.export_ban(m.countries[0], "all", "all", pct)
            assert res["summary"]["d_output"] <= 1e-9
            assert res["band"]["high"] <= res["band"]["central"] <= res["band"]["low"] <= 1e-9


def test_export_ban_band_is_ordered_by_pass_through(any_model):
    m = any_model
    res = m.export_ban(pick_country(m), "all", "all", 0.3, phi=(0.25, 0.5, 1.0))
    b = res["band"]
    # downstream loss grows with pass-through, so the band is monotone (loss is negative)
    assert b["high"] <= b["central"] <= b["low"]
    assert b["central"] == pytest.approx(res["summary"]["d_output"], rel=1e-9)


# ------------------------------------------------------------------------ aggregation identities
def _result_cases(m):
    c = pick_country(m)
    return {
        "demand_drop": m.demand_drop(c, "all", 0.25),
        "export_ban": m.export_ban(c, m.sectors[: max(1, m.S // 2)], "all", 0.35),
    }


@pytest.mark.parametrize("kind", ["demand_drop", "export_ban"])
def test_world_value_added_change_equals_sum_over_countries_and_over_sectors(any_model, kind):
    res = _result_cases(any_model)[kind]
    world = res["summary"]["d_va"]
    scale = max(1.0, abs(world))
    assert sum(r["d_va"] for r in res["by_country"]) == pytest.approx(world, rel=1e-9, abs=1e-9 * scale)
    assert sum(r["d_va"] for r in res["by_sector"]) == pytest.approx(world, rel=1e-9, abs=1e-9 * scale)
    assert world <= 1e-9 * any_model.x.sum()           # and it is a loss


@pytest.mark.parametrize("kind", ["demand_drop", "export_ban"])
def test_by_country_output_changes_sum_to_the_summary_total(any_model, kind):
    res = _result_cases(any_model)[kind]
    total = res["summary"]["d_output"]
    scale = max(1.0, abs(total))
    assert sum(r["d_output"] for r in res["by_country"]) == pytest.approx(total, rel=1e-9, abs=1e-9 * scale)
    assert sum(r["d_output"] for r in res["by_sector"]) == pytest.approx(total, rel=1e-9, abs=1e-9 * scale)
    assert res["summary"]["pct_world_output"] == pytest.approx(100 * total / any_model.x.sum(), rel=1e-9)


@pytest.mark.parametrize("kind", ["demand_drop", "export_ban"])
def test_country_output_change_is_upstream_plus_downstream(any_model, kind):
    res = _result_cases(any_model)[kind]
    for r in res["by_country"]:
        assert r["d_output"] == pytest.approx(r["upstream"] + r["downstream"], rel=1e-9, abs=1e-6)


def test_top_rows_are_sorted_by_absolute_loss_and_bounded(any_model):
    res = _result_cases(any_model)["export_ban"]
    mags = [abs(r["d_output"]) for r in res["top_rows"]]
    assert mags == sorted(mags, reverse=True)
    assert len(res["top_rows"]) <= 50
    assert len(res["edges"]) <= 100


# ------------------------------------------------------------------------ Woodbury vs dense (real table)
def dense_extraction(m: IOModel, exporter: str, sector_codes, dest_codes, pct: float):
    """Independent reference for an export ban: scale the rows explicitly and re-solve (I - A*) dx = f*
    with a dense solve; downstream lost deliveries d and the full Ghosh solve."""
    A = dense_A(m)
    f = m.F.sum(axis=1)
    e = m.countries.index(exporter)
    s_idx = [m.sectors.index(c) for c in sector_codes]
    d_idx = [m.countries.index(c) for c in dest_codes if c != exporter]
    A_star, f_star, d = A.copy(), f.copy(), np.zeros(m.n)
    for s in s_idx:
        i = e * m.S + s
        for dst in d_idx:
            cols = slice(dst * m.S, (dst + 1) * m.S)
            A_star[i, cols] *= (1 - pct)
            d[cols] -= pct * m.Z[i, cols]
            f_star[i] -= pct * m.F[i, dst]
    x_hat = np.linalg.solve(np.eye(m.n) - A, f)
    dx_up = np.linalg.solve(np.eye(m.n) - A_star, f_star) - x_hat
    x_safe = np.where(m.x > 0, m.x, 1.0)
    B = m.Z / x_safe[:, None]
    B[m.x <= 0, :] = 0.0
    dn_full = np.linalg.solve((np.eye(m.n) - B).T, d)
    return dx_up, dn_full


@pytest.mark.real
def test_low_rank_woodbury_path_agrees_with_dense_resolve_on_real_table(real_model):
    m = real_model
    goods = [c for c, g in zip(m.sectors, m.is_goods) if g]
    dests = ["USA", "DEU", "NLD", "JPN", "ROW"]
    pct = 0.3
    dx_up, dn_full = dense_extraction(m, "CHN", goods, dests, pct)
    res = m.export_ban("CHN", goods, dests, pct, phi=(0.25, 0.5, 1.0))
    up_c = dx_up.reshape(m.C, m.S).sum(axis=1)
    dn_c = (0.5 * dn_full).reshape(m.C, m.S).sum(axis=1)
    got = {r["iso3"]: r for r in res["by_country"]}
    for i, iso in enumerate(m.countries):
        assert got[iso]["upstream"] == pytest.approx(up_c[i], rel=1e-7, abs=1e-5)
        assert got[iso]["downstream"] == pytest.approx(dn_c[i], rel=1e-7, abs=1e-5)
    assert res["summary"]["d_output"] == pytest.approx(dx_up.sum() + 0.5 * dn_full.sum(), rel=1e-8)
    assert res["band"]["low"] == pytest.approx(dx_up.sum() + 0.25 * dn_full.sum(), rel=1e-8)
    assert res["band"]["high"] == pytest.approx(dx_up.sum() + 1.0 * dn_full.sum(), rel=1e-8)
    # the case is genuinely low-rank: 23 goods rows < 1200
    assert len(goods) < 1200


@pytest.mark.real
def test_full_row_cut_above_1200_rows_uses_dense_fallback_and_agrees_with_independent_solve(real_model):
    """A cut over all 56 sectors of 22 supplying economies is 1232 rows (> 1200), which makes
    _solve_modified leave the Woodbury path for a dense solve. Compare that branch with an
    independent solve of the modified system."""
    m = real_model
    from backend.model import Cut
    sup = np.arange(0, 22)                              # 22 supplying economies x 56 sectors = 1232 rows
    dest = np.array([m.countries.index("NLD")])
    assert len(sup) * m.S > 1200 and m.countries.index("NLD") not in sup
    pct = 0.2
    cut = Cut(m.rows(sup, np.arange(m.S)), dest, pct)
    got = m.eval_cuts([cut])["dx_up"]
    A = dense_A(m)
    f = m.F.sum(axis=1)
    A_star, f_star = A.copy(), f.copy()
    d0 = dest[0]
    for c in sup:
        for s in range(m.S):
            i = c * m.S + s
            A_star[i, d0 * m.S:(d0 + 1) * m.S] *= (1 - pct)
            f_star[i] -= pct * m.F[i, d0]
    ref = np.linalg.solve(np.eye(m.n) - A_star, f_star) - np.linalg.solve(np.eye(m.n) - A, f)
    assert np.max(np.abs(got - ref)) / np.abs(ref).max() < 1e-8


# ------------------------------------------------------------------------ port closure on real data
@pytest.mark.real
class TestRealPortClosure:
    """Rotterdam-like case: NLD, 68.1 % of maritime exports, 76.05 % of maritime imports, 10 days."""
    ARGS = dict(share_export_pct=68.1, share_import_pct=76.05, days=10, maritime_share=0.8)

    def test_exports_direction_equals_export_ban_on_goods_to_all_foreign_destinations(self, real_model):
        m = real_model
        theta = 68.1 / 100 * 10 / 365 * 0.8
        pc = m.port_closure("NLD", direction="exports", **self.ARGS)
        goods = [c for c, g in zip(m.sectors, m.is_goods) if g]
        eb = m.export_ban("NLD", goods, "all", theta)
        assert pc["summary"]["d_output"] == pytest.approx(eb["summary"]["d_output"], rel=1e-10)

    def test_both_downstream_is_exact_sum_of_exports_only_and_imports_only(self, real_model):
        # Ghosh is linear in the lost-delivery vector; export and import cuts touch disjoint cells.
        m = real_model
        b = {r["iso3"]: r["downstream"] for r in m.port_closure("NLD", direction="both", **self.ARGS)["by_country"]}
        e = {r["iso3"]: r["downstream"] for r in m.port_closure("NLD", direction="exports", **self.ARGS)["by_country"]}
        i = {r["iso3"]: r["downstream"] for r in m.port_closure("NLD", direction="imports", **self.ARGS)["by_country"]}
        scale = max(abs(v) for v in b.values())
        for iso in b:
            assert b[iso] == pytest.approx(e[iso] + i[iso], rel=1e-9, abs=1e-9 * scale)

    def test_both_total_is_a_loss_and_close_to_the_sum_of_the_two_sides(self, real_model):
        # Upstream is nonlinear in the cuts (cuts interact through A*), but the interaction is second
        # order in theta (theta ~ 1.1 % and 1.7 % here), so both ~= exports + imports within 5 %.
        m = real_model
        kw = self.ARGS
        b = m.port_closure("NLD", direction="both", **kw)["summary"]["d_output"]
        e = m.port_closure("NLD", direction="exports", **kw)["summary"]["d_output"]
        i = m.port_closure("NLD", direction="imports", **kw)["summary"]["d_output"]
        assert b < 0 and e < 0 and i < 0
        assert b == pytest.approx(e + i, rel=0.05)

    def test_imports_direction_matches_independent_dense_solve(self, real_model):
        # imports: every foreign supplier's goods rows scaled by (1 - theta_m) in NLD's columns
        m = real_model
        theta = 76.05 / 100 * 10 / 365 * 0.8
        nld = m.countries.index("NLD")
        A = dense_A(m)
        f = m.F.sum(axis=1)
        A_star, f_star = A.copy(), f.copy()
        d = np.zeros(m.n)
        goods = np.flatnonzero(m.is_goods)
        for c in range(m.C):
            if c == nld:
                continue
            for s in goods:
                i = c * m.S + s
                cols = slice(nld * m.S, (nld + 1) * m.S)
                A_star[i, cols] *= (1 - theta)
                d[cols] -= theta * m.Z[i, cols]
                f_star[i] -= theta * m.F[i, nld]
        dx_up = np.linalg.solve(np.eye(m.n) - A_star, f_star) - np.linalg.solve(np.eye(m.n) - A, f)
        res = m.port_closure("NLD", direction="imports", **self.ARGS)
        up_c = dx_up.reshape(m.C, m.S).sum(axis=1)
        got = {r["iso3"]: r["upstream"] for r in res["by_country"]}
        for k, iso in enumerate(m.countries):
            assert got[iso] == pytest.approx(up_c[k], rel=1e-7, abs=1e-4)

    def test_longer_closure_loses_more(self, real_model):
        m = real_model
        short = m.port_closure("NLD", direction="both", **{**self.ARGS, "days": 5})["summary"]["d_output"]
        long_ = m.port_closure("NLD", direction="both", **{**self.ARGS, "days": 20})["summary"]["d_output"]
        assert long_ < short < 0
