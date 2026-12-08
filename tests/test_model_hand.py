"""Hand-computed checks of backend/model.py on tiny models with round numbers.

Every expected number below is derived on paper (shown in comments) or by explicit
numpy.linalg algebra written in this file, never by calling the model's own helpers
(L, G, eval_cuts, downstream, ...) to produce the expectation.

Convention: index i = country_index * S + sector_index; Z[i, j] is what supplier row i sells
to buyer column j; F[i, d] is final demand of economy d for row i's output.
"""
from __future__ import annotations

import numpy as np
import pytest

from backend.model import Cut, IOModel, UnknownCode


def by_iso(res):
    return {r["iso3"]: r for r in res["by_country"]}


# =====================================================================================
# 2 economies x 1 sector
#
#            buyer AAA  buyer BBB | final demand AAA, BBB | output x
# AAA sells      20         40    |      30        10      |   100
# BBB sells      10         60    |      20       110      |   200
#
# f = row sums of F = [40, 130];  check x = Z.1 + f:  20+40+40 = 100, 10+60+130 = 200.
# va = x - column sums of Z = [100-30, 200-100] = [70, 100].
# A[i,j] = Z[i,j]/x[j]  =  [[20/100, 40/200], [10/100, 60/200]] = [[.2, .2], [.1, .3]]
# B[i,j] = Z[i,j]/x[i]  =  [[20/100, 40/100], [10/200, 60/200]] = [[.2, .4], [.05, .3]]
# I - A = [[.8, -.2], [-.1, .7]], det = .56 - .02 = .54, (I-A)^-1 = 1/.54 [[.7, .2], [.1, .8]]
# =====================================================================================
A_2x1 = np.array([[0.2, 0.2], [0.1, 0.3]])
B_2x1 = np.array([[0.2, 0.4], [0.05, 0.3]])
F_VEC_2x1 = np.array([40.0, 130.0])
X_2x1 = np.array([100.0, 200.0])


class TestCoefficientsAndLeontief:
    def test_technical_coefficients_match_hand_values(self, m2x1):
        assert m2x1.A == pytest.approx(A_2x1, abs=1e-15)

    def test_ghosh_allocation_coefficients_match_hand_values(self, m2x1):
        assert m2x1.B == pytest.approx(B_2x1, abs=1e-15)

    def test_final_demand_vector_is_row_sum_of_F(self, m2x1):
        assert m2x1.f == pytest.approx(F_VEC_2x1)

    def test_leontief_inverse_matches_closed_form(self, m2x1):
        # (I-A)^-1 = 1/.54 * [[.7, .2], [.1, .8]]
        expected = np.array([[0.7, 0.2], [0.1, 0.8]]) / 0.54
        assert m2x1.L == pytest.approx(expected, rel=1e-12)

    def test_leontief_identity_reproduces_gross_output(self, m2x1):
        # x = (I - A)^-1 f: hand check of row 0: (.7*40 + .2*130)/.54 = (28 + 26)/.54 = 100
        #                      row 1: (.1*40 + .8*130)/.54 = (4 + 104)/.54 = 200
        x = np.linalg.solve(np.eye(2) - A_2x1, F_VEC_2x1)  # independent solve
        assert x == pytest.approx(X_2x1, rel=1e-12)
        assert m2x1.x_hat == pytest.approx(X_2x1, rel=1e-12)
        assert m2x1.residual < 1e-12

    def test_value_added_ratio(self, m2x1):
        # va/x = [70/100, 100/200] = [.7, .5]
        assert m2x1.va_ratio == pytest.approx([0.7, 0.5])

    def test_zero_output_sector_gets_zero_column_not_nan(self):
        # sector BBB.C1 has x = 0 and sells/buys nothing: A column must be 0, not NaN/inf
        m = IOModel([[10, 0], [0, 0]], [[20, 0], [0, 0]], [30, 0], [20, 0], ["AAA", "BBB"], ["C1"])
        assert np.isfinite(m.A).all() and np.isfinite(m.B).all()
        assert m.A[:, 1].tolist() == [0.0, 0.0]


class TestDemandDrop2x1:
    # AAA's final demand falls 10%:
    #   df = -0.1 * F[:, AAA] = -0.1 * [30, 20] = [-3, -2]
    #   dx = (I-A)^-1 df = 1/.54 * [.7*(-3) + .2*(-2), .1*(-3) + .8*(-2)]
    #      = 1/.54 * [-2.5, -1.9] = [-125/27, -95/27] = [-4.6296, -3.5185]
    #   total dx = -220/27 = -8.1481
    #   dva = [.7, .5] * dx = [-87.5/27, -47.5/27]; total = -135/27 = -5 exactly
    #   pct of world output (300) = 100 * (-220/27) / 300 = -2.7160 %
    DX = np.array([-125 / 27, -95 / 27])

    def test_dx_matches_hand_value_and_independent_solve(self, m2x1):
        res = m2x1.demand_drop("AAA", "all", 0.1)
        df = -0.1 * np.array([30.0, 20.0])
        dx_indep = np.linalg.solve(np.eye(2) - A_2x1, df)
        assert dx_indep == pytest.approx(self.DX, rel=1e-12)
        got = by_iso(res)
        assert got["AAA"]["d_output"] == pytest.approx(-125 / 27, rel=1e-12)
        assert got["BBB"]["d_output"] == pytest.approx(-95 / 27, rel=1e-12)
        assert res["summary"]["d_output"] == pytest.approx(-220 / 27, rel=1e-12)

    def test_value_added_change_is_minus_five(self, m2x1):
        res = m2x1.demand_drop("AAA", "all", 0.1)
        assert res["summary"]["d_va"] == pytest.approx(-5.0, rel=1e-12)
        got = by_iso(res)
        assert got["AAA"]["d_va"] == pytest.approx(-87.5 / 27, rel=1e-12)
        assert got["BBB"]["d_va"] == pytest.approx(-47.5 / 27, rel=1e-12)

    def test_percent_changes(self, m2x1):
        res = m2x1.demand_drop("AAA", "all", 0.1)
        assert res["summary"]["pct_world_output"] == pytest.approx(100 * (-220 / 27) / 300, rel=1e-12)
        got = by_iso(res)
        assert got["AAA"]["pct_output"] == pytest.approx(100 * (-125 / 27) / 100, rel=1e-12)
        assert got["BBB"]["pct_output"] == pytest.approx(100 * (-95 / 27) / 200, rel=1e-12)

    def test_demand_drop_has_no_downstream_part_and_a_degenerate_band(self, m2x1):
        res = m2x1.demand_drop("AAA", "all", 0.1)
        assert all(r["downstream"] == 0.0 for r in res["by_country"])
        total = -220 / 27
        assert res["band"] == pytest.approx({"low": total, "central": total, "high": total})

    def test_bilateral_edge_changes(self, m2x1):
        # e[i,j] = A[i,j] * dx[j]  (+ final-demand cut from j=AAA's own demand column, off-diagonal only)
        #   BBB -> AAA: .1 * (-125/27) + (-0.1 * F[BBB, AAA] = -2) = -12.5/27 - 54/27 = -66.5/27
        #   AAA -> BBB: .2 * (-95/27) = -19/27
        res = m2x1.demand_drop("AAA", "all", 0.1)
        edges = {(e["source"], e["target"]): e["d_value"] for e in res["edges"]}
        assert set(edges) == {("BBB", "AAA"), ("AAA", "BBB")}
        assert edges[("BBB", "AAA")] == pytest.approx(-66.5 / 27, rel=1e-12)
        assert edges[("AAA", "BBB")] == pytest.approx(-19 / 27, rel=1e-12)

    def test_demand_drop_on_other_economy(self, m2x1):
        # BBB's demand falls 50%: df = -.5 * [10, 110] = [-5, -55]
        # dx = 1/.54 [.7*(-5) + .2*(-55), .1*(-5) + .8*(-55)] = 1/.54 [-14.5, -44.5]
        res = m2x1.demand_drop("BBB", "all", 0.5)
        got = by_iso(res)
        assert got["AAA"]["d_output"] == pytest.approx(-14.5 / 0.54, rel=1e-12)
        assert got["BBB"]["d_output"] == pytest.approx(-44.5 / 0.54, rel=1e-12)


class TestExportBan2x1:
    # AAA cuts 50% of its deliveries to BBB (the model has one sector, so "all" = that sector).
    #
    # Upstream (hypothetical extraction): A*[AAA->BBB] = .2 * .5 = .1, F*[AAA, BBB] = 10 * .5 = 5
    #   A* = [[.2, .1], [.1, .3]], f* = [30 + 5, 130] = [35, 130]
    #   I - A* = [[.8, -.1], [-.1, .7]], det = .56 - .01 = .55, inverse = 1/.55 [[.7, .1], [.1, .8]]
    #   x* = 1/.55 [.7*35 + .1*130, .1*35 + .8*130] = 1/.55 [37.5, 107.5] = [750/11, 2150/11]
    #   dx_up = x* - x = [750/11 - 1100/11, 2150/11 - 2200/11] = [-350/11, -50/11]; total -400/11
    #
    # Downstream (Ghosh): lost deliveries by buyer d = -.5 * Z[AAA, BBB] in BBB's column = [0, -20]
    #   (I - B)^T = [[.8, -.05], [-.4, .7]], det = .56 - .02 = .54,
    #   inverse = 1/.54 [[.7, .05], [.4, .8]]
    #   dx_down_full = 1/.54 [.05*(-20), .8*(-20)] = [-1/.54, -16/.54] = [-50/27, -800/27]; total -850/27
    UP = np.array([-350 / 11, -50 / 11])
    DOWN_FULL = np.array([-50 / 27, -800 / 27])

    def test_upstream_matches_hand_value_and_independent_dense_solve(self, m2x1):
        a_star = np.array([[0.2, 0.1], [0.1, 0.3]])
        f_star = np.array([35.0, 130.0])
        dx_indep = np.linalg.solve(np.eye(2) - a_star, f_star) - X_2x1
        assert dx_indep == pytest.approx(self.UP, rel=1e-12)
        res = m2x1.export_ban("AAA", "all", "all", 0.5, phi=(0.0, 0.0, 0.0))
        got = by_iso(res)
        assert got["AAA"]["upstream"] == pytest.approx(-350 / 11, rel=1e-10)
        assert got["BBB"]["upstream"] == pytest.approx(-50 / 11, rel=1e-10)

    def test_downstream_ghosh_matches_hand_value_and_independent_solve(self, m2x1):
        d = np.array([0.0, -0.5 * 40.0])
        i_minus_b_t = (np.eye(2) - B_2x1).T
        dx_indep = np.linalg.solve(i_minus_b_t, d)
        assert dx_indep == pytest.approx(self.DOWN_FULL, rel=1e-12)
        res = m2x1.export_ban("AAA", "all", "all", 0.5, phi=(1.0, 1.0, 1.0))
        got = by_iso(res)
        assert got["AAA"]["downstream"] == pytest.approx(-50 / 27, rel=1e-10)
        assert got["BBB"]["downstream"] == pytest.approx(-800 / 27, rel=1e-10)

    @pytest.mark.parametrize("phi", [(0.25, 0.5, 1.0), (0.0, 0.0, 0.0), (0.1, 0.2, 0.3), (1.0, 1.0, 1.0)])
    def test_downstream_scales_with_pass_through(self, m2x1, phi):
        res = m2x1.export_ban("AAA", "all", "all", 0.5, phi=phi)
        got = by_iso(res)
        pc = phi[1]
        assert got["AAA"]["downstream"] == pytest.approx(pc * -50 / 27, abs=1e-9)
        assert got["BBB"]["downstream"] == pytest.approx(pc * -800 / 27, abs=1e-9)
        up_total = -400 / 11
        down_total = -850 / 27
        assert res["summary"]["d_output"] == pytest.approx(up_total + pc * down_total, rel=1e-10)
        assert res["band"]["low"] == pytest.approx(up_total + phi[0] * down_total, rel=1e-10)
        assert res["band"]["central"] == pytest.approx(up_total + phi[1] * down_total, rel=1e-10)
        assert res["band"]["high"] == pytest.approx(up_total + phi[2] * down_total, rel=1e-10)

    def test_default_band_values_and_ordering(self, m2x1):
        # default phi = .25 / .5 / 1: totals -400/11 + phi * (-850/27)
        res = m2x1.export_ban("AAA", "all", "all", 0.5)
        up, dn = -400 / 11, -850 / 27
        b = res["band"]
        assert b["low"] == pytest.approx(up + 0.25 * dn)       # -44.2340
        assert b["central"] == pytest.approx(up + 0.5 * dn)    # -52.1044
        assert b["high"] == pytest.approx(up + 1.0 * dn)       # -67.8451
        # all three are losses; more pass-through means a bigger loss, so numerically high <= central <= low <= 0
        assert b["high"] <= b["central"] <= b["low"] <= 0
        assert res["summary"]["d_output"] == pytest.approx(b["central"])

    def test_value_added_change(self, m2x1):
        # dx_total (central, phi .5) = up + .5 * down_full ; dva = [.7, .5] * dx_total
        dx = self.UP + 0.5 * self.DOWN_FULL
        expected = 0.7 * dx[0] + 0.5 * dx[1]
        res = m2x1.export_ban("AAA", "all", "all", 0.5)
        assert res["summary"]["d_va"] == pytest.approx(expected, rel=1e-10)

    def test_bilateral_edge_change_for_the_cut_flow(self, m2x1):
        # New AAA->BBB deliveries = A*[0,1] * x_new[BBB] (intermediate) + F*[AAA,BBB] (final)
        #                         = .1 * x_new[BBB] + 5 ; old = 40 + 10 = 50
        dx = self.UP + 0.5 * self.DOWN_FULL
        x_new_b = 200 + dx[1]
        expected = (0.1 * x_new_b + 5) - 50
        res = m2x1.export_ban("AAA", "all", "all", 0.5)
        edges = {(e["source"], e["target"]): e["d_value"] for e in res["edges"]}
        assert edges[("AAA", "BBB")] == pytest.approx(expected, rel=1e-9)

    def test_exporter_own_deliveries_are_never_cut(self, m2x1):
        # Asking to ban exports to AAA itself and BBB gives the same answer as BBB alone
        a = m2x1.export_ban("AAA", "all", ["AAA", "BBB"], 0.5)
        b = m2x1.export_ban("AAA", "all", ["BBB"], 0.5)
        assert a["summary"] == pytest.approx(b["summary"])
        assert [r["d_output"] for r in a["by_country"]] == pytest.approx([r["d_output"] for r in b["by_country"]])

    def test_only_self_as_destination_is_an_error(self, m2x1):
        with pytest.raises(ValueError, match="no destination"):
            m2x1.export_ban("AAA", "all", ["AAA"], 0.5)

    def test_unknown_codes_raise_unknown_code(self, m2x1):
        with pytest.raises(UnknownCode):
            m2x1.export_ban("ZZZ", "all", "all", 0.5)
        with pytest.raises(UnknownCode):
            m2x1.export_ban("AAA", ["NOPE"], "all", 0.5)
        with pytest.raises(UnknownCode):
            m2x1.export_ban("AAA", "all", ["ZZZ"], 0.5)


# =====================================================================================
# 2 economies x 2 sectors (C1 goods, J1 service). Rows/cols: AAA.C1, AAA.J1, BBB.C1, BBB.J1
# Z = [[10, 20, 10,  0],      x = 100 for every row, f = [60, 80, 60, 80]
#      [ 0, 10,  0, 10],      A = Z / 100  (all x are 100)
#      [10,  0, 20, 10],      va = x - column sums of Z = [80, 60, 70, 70]
#      [ 0, 10,  0, 10]]
# =====================================================================================
Z_2x2 = np.array([[10, 20, 10, 0], [0, 10, 0, 10], [10, 0, 20, 10], [0, 10, 0, 10]], dtype=float)
F_2x2 = np.array([[40, 20], [60, 20], [20, 40], [30, 50]], dtype=float)


def dense_ban(Z, F, x, C, S, exporter, sec_idx, dest_countries, pct):
    """Independent reference: modify A and F explicitly and solve the full dense system.
    Returns (dx_up, d_lost) where d_lost[j] is the lost delivery value to buyer j."""
    n = C * S
    A = Z / x[None, :]
    f = F.sum(axis=1)
    A_star, f_star = A.copy(), f.copy()
    d = np.zeros(n)
    for s in sec_idx:
        i = exporter * S + s
        for dest in dest_countries:
            if dest == exporter:
                continue
            for k in range(S):
                j = dest * S + k
                A_star[i, j] *= (1 - pct)
                d[j] -= pct * Z[i, j]
            f_star[i] -= pct * F[i, dest]
    x_star = np.linalg.solve(np.eye(n) - A_star, f_star)
    x_hat = np.linalg.solve(np.eye(n) - A, f)
    return x_star - x_hat, d


class TestSmallModel2x2:
    def test_coefficients_and_identity(self, m2x2):
        assert m2x2.A == pytest.approx(Z_2x2 / 100.0)
        x = np.linalg.solve(np.eye(4) - Z_2x2 / 100.0, F_2x2.sum(axis=1))
        assert x == pytest.approx([100.0] * 4, rel=1e-12)
        assert m2x2.residual < 1e-12
        assert m2x2.va_ratio == pytest.approx([0.8, 0.6, 0.7, 0.7])

    def test_goods_flag_follows_sector_code_letter(self, m2x2):
        assert m2x2.is_goods.tolist() == [True, False]

    def test_sector_specific_ban_matches_dense_solve(self, m2x2):
        # AAA cuts 40% of its C1 deliveries to BBB (sector J1 untouched)
        dx_up, d = dense_ban(Z_2x2, F_2x2, np.full(4, 100.0), 2, 2, 0, [0], [1], 0.4)
        B = Z_2x2 / 100.0  # x_i = 100 so B == A numerically
        dn_full = np.linalg.solve((np.eye(4) - B).T, d)
        res = m2x2.export_ban("AAA", ["C1"], ["BBB"], 0.4, phi=(0.25, 0.5, 1.0))
        got = by_iso(res)
        assert got["AAA"]["upstream"] == pytest.approx(dx_up[:2].sum(), rel=1e-9)
        assert got["BBB"]["upstream"] == pytest.approx(dx_up[2:].sum(), rel=1e-9)
        assert got["AAA"]["downstream"] == pytest.approx(0.5 * dn_full[:2].sum(), rel=1e-9)
        assert got["BBB"]["downstream"] == pytest.approx(0.5 * dn_full[2:].sum(), rel=1e-9)
        tot_up, tot_dn = dx_up.sum(), dn_full.sum()
        assert res["band"]["low"] == pytest.approx(tot_up + 0.25 * tot_dn, rel=1e-9)
        assert res["band"]["central"] == pytest.approx(tot_up + 0.5 * tot_dn, rel=1e-9)
        assert res["band"]["high"] == pytest.approx(tot_up + 1.0 * tot_dn, rel=1e-9)

    def test_lost_deliveries_vector_only_names_buyers_in_destination_economy(self, m2x2):
        # d[j] = -pct * sum over cut rows of Z[row, j]; cut row AAA.C1 -> BBB columns 2, 3:
        #   d = [0, 0, -.4*10, -.4*0] = [0, 0, -4, 0]
        cut = Cut(rows=np.array([0]), dests=np.array([1]), pct=0.4)
        r = m2x2.eval_cuts([cut])
        assert r["d_lost"] == pytest.approx([0.0, 0.0, -4.0, 0.0])

    def test_cut_never_touches_exporters_own_cells(self, m2x2):
        # a cut that lists the exporter itself among its destinations must leave its own cells alone
        cut = Cut(rows=np.array([0, 1]), dests=np.array([0, 1]), pct=0.5)
        r = m2x2.eval_cuts([cut])
        # d only has entries in BBB's columns (2, 3)
        assert r["d_lost"][:2].tolist() == [0.0, 0.0]
        assert r["dflow"][0, 0] == 0.0
        same = m2x2.eval_cuts([Cut(rows=np.array([0, 1]), dests=np.array([1]), pct=0.5)])
        assert r["dx_up"] == pytest.approx(same["dx_up"])

    def test_sector_selection_by_code_list_equals_all_when_all_listed(self, m2x2):
        a = m2x2.export_ban("AAA", "all", "all", 0.3)
        b = m2x2.export_ban("AAA", ["J1", "C1"], "all", 0.3)
        assert a["summary"] == pytest.approx(b["summary"])


class TestPortClosureSmall:
    """Port closure maps to export_ban / import extraction at theta = share/100 * days/365 * maritime."""

    def test_exports_only_equals_export_ban_on_goods_at_theta(self, m2x2):
        # share_export 50 %, 73 days (= 365/5), maritime .8 -> theta_x = .5 * .2 * .8 = .08
        pc = m2x2.port_closure("AAA", 50.0, 0.0, 73, "exports", 0.8)
        eb = m2x2.export_ban("AAA", ["C1"], "all", 0.08)   # C1 is the only goods sector
        assert pc["summary"]["d_output"] == pytest.approx(eb["summary"]["d_output"], rel=1e-12)
        assert pc["summary"]["d_va"] == pytest.approx(eb["summary"]["d_va"], rel=1e-12)

    def test_band_uses_plus_minus_point_one_on_maritime_share(self, m2x2):
        # low: theta from maritime .7 at phi_low = .25; high: maritime .9 at phi_high = 1.0
        pc = m2x2.port_closure("AAA", 50.0, 0.0, 73, "exports", 0.8)
        lo = m2x2.export_ban("AAA", ["C1"], "all", 0.5 * 0.2 * 0.7, phi=(0.25, 0.25, 0.25))
        hi = m2x2.export_ban("AAA", ["C1"], "all", 0.5 * 0.2 * 0.9, phi=(1.0, 1.0, 1.0))
        assert pc["band"]["low"] == pytest.approx(lo["summary"]["d_output"], rel=1e-12)
        assert pc["band"]["high"] == pytest.approx(hi["summary"]["d_output"], rel=1e-12)
        assert pc["band"]["high"] <= pc["band"]["central"] <= pc["band"]["low"] <= 0

    def test_imports_only_matches_dense_solve(self, m2x2):
        # share_import 40 %, 73 days, maritime .8 -> theta_m = .4 * .2 * .8 = .064
        # imports into AAA: BBB's goods rows (row 2) scaled by (1 - theta_m) in AAA's columns (0, 1)
        theta = 0.4 * 0.2 * 0.8
        dx_up, d = dense_ban(Z_2x2, F_2x2, np.full(4, 100.0), 2, 2, 1, [0], [0], theta)
        dn_full = np.linalg.solve((np.eye(4) - Z_2x2 / 100.0).T, d)
        pc = m2x2.port_closure("AAA", 0.0, 40.0, 73, "imports", 0.8)
        got = by_iso(pc)
        assert got["AAA"]["upstream"] == pytest.approx(dx_up[:2].sum(), rel=1e-9)
        assert got["BBB"]["upstream"] == pytest.approx(dx_up[2:].sum(), rel=1e-9)
        assert got["AAA"]["downstream"] == pytest.approx(0.5 * dn_full[:2].sum(), rel=1e-9)
        assert got["BBB"]["downstream"] == pytest.approx(0.5 * dn_full[2:].sum(), rel=1e-9)

    def test_zero_shares_refuses_with_a_clear_error(self, m2x2):
        with pytest.raises(ValueError, match="nothing is closed"):
            m2x2.port_closure("AAA", 0.0, 0.0, 30, "both", 0.8)

    def test_direction_exports_ignores_import_share(self, m2x2):
        with pytest.raises(ValueError, match="nothing is closed"):
            m2x2.port_closure("AAA", 0.0, 50.0, 30, "exports", 0.8)

    def test_both_downstream_is_sum_of_exports_and_imports_downstream(self, m2x2):
        # Ghosh propagation is linear in the lost-delivery vector and the two cuts touch disjoint
        # cells, so downstream(both) = downstream(exports only) + downstream(imports only)
        kw = dict(days=73, maritime_share=0.8)
        b = by_iso(m2x2.port_closure("AAA", 50.0, 40.0, direction="both", **kw))
        e = by_iso(m2x2.port_closure("AAA", 50.0, 40.0, direction="exports", **kw))
        i = by_iso(m2x2.port_closure("AAA", 50.0, 40.0, direction="imports", **kw))
        for iso in ("AAA", "BBB"):
            assert b[iso]["downstream"] == pytest.approx(e[iso]["downstream"] + i[iso]["downstream"], rel=1e-9)

    def test_both_loses_at_least_as_much_as_either_side_alone_when_final_demand_is_positive(self, m2x2):
        # all A >= 0 and F >= 0 here, so extracting more can only lower output
        kw = dict(days=73, maritime_share=0.8)
        b = m2x2.port_closure("AAA", 50.0, 40.0, direction="both", **kw)["summary"]["d_output"]
        e = m2x2.port_closure("AAA", 50.0, 40.0, direction="exports", **kw)["summary"]["d_output"]
        i = m2x2.port_closure("AAA", 50.0, 40.0, direction="imports", **kw)["summary"]["d_output"]
        assert b <= min(e, i) <= 0


class TestConstructorValidation:
    def test_wrong_shapes_are_rejected(self):
        with pytest.raises(ValueError, match="Z must be"):
            IOModel(np.zeros((3, 3)), np.zeros((2, 2)), np.ones(2), np.ones(2), ["A", "B"], ["C1"])
        with pytest.raises(ValueError, match="F must be"):
            IOModel(np.zeros((2, 2)), np.zeros((2, 3)), np.ones(2), np.ones(2), ["A", "B"], ["C1"])
        with pytest.raises(ValueError, match="length n"):
            IOModel(np.zeros((2, 2)), np.zeros((2, 2)), np.ones(3), np.ones(2), ["A", "B"], ["C1"])
