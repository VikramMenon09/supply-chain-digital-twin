"""Pure input-output model: Leontief (upstream), Ghosh (downstream) and shock functions.

No file or network access. Works for any C countries x S sectors. Index convention:
row/column i = country_index * S + sector_index. F has one column per economy.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np


class UnknownCode(KeyError):
    """Raised when a country or sector code is not in the model."""


@dataclass
class Cut:
    """Remove `pct` of the deliveries from `rows` into the economies `dests`."""
    rows: np.ndarray     # row indices (suppliers)
    dests: np.ndarray    # destination country indices
    pct: float


class IOModel:
    def __init__(self, Z, F, x, va, countries: Sequence[str], sectors: Sequence[str]):
        self.countries = [str(c) for c in countries]
        self.sectors = [str(s) for s in sectors]
        C, S = len(self.countries), len(self.sectors)
        n = C * S
        self.C, self.S, self.n = C, S, n
        self.Z = np.asarray(Z, dtype=np.float64)
        self.F = np.asarray(F, dtype=np.float64)
        self.x = np.asarray(x, dtype=np.float64)
        self.va = np.asarray(va, dtype=np.float64)
        if self.Z.shape != (n, n):
            raise ValueError(f"Z must be {n}x{n}, got {self.Z.shape}")
        if self.F.shape != (n, C):
            raise ValueError(f"F must be {n}x{C}, got {self.F.shape}")
        if self.x.shape != (n,) or self.va.shape != (n,):
            raise ValueError("x and va must have length n")
        self.f = self.F.sum(axis=1)
        self.country_of = np.repeat(np.arange(C), S)
        self.sector_of = np.tile(np.arange(S), C)
        self.is_goods = np.array([s[:1] in ("A", "B", "C") for s in self.sectors])
        pos = self.x > 0
        safe = np.where(pos, self.x, 1.0)
        self.A = self.Z / safe[None, :]
        self.A[:, ~pos] = 0.0
        self.B = self.Z / safe[:, None]
        self.B[~pos, :] = 0.0
        eye = np.eye(n)
        self.L = np.linalg.inv(eye - self.A)      # Leontief inverse, cached
        self.G = np.linalg.inv(eye - self.B)      # Ghosh inverse, cached
        self.x_hat = self.L @ self.f
        self.residual = float(np.max(np.abs(self.x - self.x_hat)) / self.x.sum())
        self.va_ratio = np.where(pos, self.va / safe, 0.0)
        self._cidx = {c: i for i, c in enumerate(self.countries)}
        self._sidx = {s: i for i, s in enumerate(self.sectors)}

    # ---- index helpers -------------------------------------------------
    def country_index(self, iso3: str) -> int:
        try:
            return self._cidx[iso3]
        except KeyError:
            raise UnknownCode(f"unknown country code {iso3!r}") from None

    def sector_indices(self, sectors) -> np.ndarray:
        if sectors == "all":
            return np.arange(self.S)
        out = []
        for c in sectors:
            if c not in self._sidx:
                raise UnknownCode(f"unknown sector code {c!r}")
            out.append(self._sidx[c])
        return np.array(sorted(set(out)), dtype=int)

    def goods_indices(self) -> np.ndarray:
        return np.flatnonzero(self.is_goods)

    def rows(self, country_idx, sector_idx) -> np.ndarray:
        c = np.atleast_1d(np.asarray(country_idx, dtype=int))
        s = np.atleast_1d(np.asarray(sector_idx, dtype=int))
        return (c[:, None] * self.S + s[None, :]).ravel()

    def cols_of(self, country_idx) -> np.ndarray:
        return self.rows(country_idx, np.arange(self.S))

    # ---- aggregates ----------------------------------------------------
    def flow_matrix(self, sector_idx=None) -> np.ndarray:
        """Economy-by-economy deliveries (intermediate + final), diagonal zeroed.
        Rows = supplying economy, columns = receiving economy. sector_idx filters supplier sectors."""
        C, S = self.C, self.S
        s = np.arange(S) if sector_idx is None else np.asarray(sector_idx, dtype=int)
        z = self.Z.reshape(C, S, C, S)[:, s].sum(axis=(1, 3))
        f = self.F.reshape(C, S, C)[:, s].sum(axis=1)
        m = z + f
        np.fill_diagonal(m, 0.0)
        return m

    # ---- core solves ---------------------------------------------------
    def _solve_modified(self, f_star: np.ndarray, R: np.ndarray, M: np.ndarray) -> np.ndarray:
        """Solve (I - A*) x = f* where A* = A with rows R reduced by M (r x n), via Woodbury."""
        y = self.L @ f_star
        r = len(R)
        if r == 0:
            return y
        if r > 1200:  # low rank no longer pays: dense solve
            Astar = self.A.copy()
            Astar[R] -= M
            return np.linalg.solve(np.eye(self.n) - Astar, f_star)
        LR = self.L[:, R]
        K = np.eye(r) + M @ LR
        t = np.linalg.solve(K, M @ y)
        return y - LR @ t

    def eval_cuts(self, cuts: Sequence[Cut]) -> dict:
        """Hypothetical extraction of `cuts`. Returns upstream dx, lost-delivery vector d,
        and the pieces needed for bilateral edge changes."""
        n, C, S = self.n, self.C, self.S
        f_star = self.f.copy()
        d_lost = np.zeros(n)
        dflow = np.zeros((C, C))          # change in final-demand deliveries origin -> destination
        recs = []                         # (rows, cols, Asub) for intermediate cut terms
        R_all = np.unique(np.concatenate([c.rows for c in cuts])) if cuts else np.array([], dtype=int)
        pos = {int(r): i for i, r in enumerate(R_all)}
        M = np.zeros((len(R_all), n))
        for c in cuts:
            if c.pct <= 0 or len(c.rows) == 0 or len(c.dests) == 0:
                continue
            cols = self.cols_of(c.dests)
            rc = self.country_of[c.rows]
            keep = (rc[:, None] != self.country_of[cols][None, :])
            Asub = self.A[np.ix_(c.rows, cols)] * keep * c.pct
            Zsub = self.Z[np.ix_(c.rows, cols)] * keep * c.pct
            fkeep = (rc[:, None] != c.dests[None, :])
            Fsub = self.F[np.ix_(c.rows, c.dests)] * fkeep * c.pct
            ridx = np.array([pos[int(r)] for r in c.rows])
            M[np.ix_(ridx, cols)] += Asub
            f_star[c.rows] -= Fsub.sum(axis=1)
            d_lost[cols] -= Zsub.sum(axis=0)
            for o in np.unique(rc):
                m = rc == o
                dflow[o, c.dests] -= Fsub[m].sum(axis=0)
            recs.append((c.rows, cols, Asub))
        x_star = self._solve_modified(f_star, R_all, M)
        return {"dx_up": x_star - self.x_hat, "d_lost": d_lost, "dflow": dflow, "recs": recs}

    def downstream(self, d_lost: np.ndarray) -> np.ndarray:
        """Ghosh propagation of lost inputs by buyer: solve((I - B).T, d)."""
        return self.G.T @ d_lost

    def edge_changes(self, dx_total: np.ndarray, dflow: np.ndarray, recs, top: int = 100) -> list[dict]:
        """Change in bilateral (economy-to-economy) deliveries implied by the output changes:
        A * dx on intermediate use, minus the extracted cells, plus final-demand cuts."""
        C, S = self.C, self.S
        e = (self.A * dx_total[None, :]).reshape(C, S, C, S).sum(axis=(1, 3))
        xn = self.x_hat + dx_total
        for rows, cols, Asub in recs:
            contrib = Asub * xn[cols][None, :]
            rc = self.country_of[rows]
            cc = self.country_of[cols]
            for o in np.unique(rc):
                m = rc == o
                col_sum = contrib[m].sum(axis=0)
                np.subtract.at(e[o], cc, col_sum)
        e = e + dflow
        np.fill_diagonal(e, 0.0)
        flat = np.argsort(-np.abs(e), axis=None)[:top]
        out = []
        for k in flat:
            i, j = divmod(int(k), C)
            if e[i, j] == 0:
                break
            out.append({"source": self.countries[i], "target": self.countries[j], "d_value": float(e[i, j])})
        return out

    # ---- result assembly -----------------------------------------------
    def summarize(self, dx_up, dx_down, band, dflow, recs, top_rows: int = 50, top_edges: int = 100) -> dict:
        C, S = self.C, self.S
        dx = dx_up + dx_down
        dva = self.va_ratio * dx
        world_x = float(self.x.sum())
        up_c = dx_up.reshape(C, S).sum(axis=1)
        dn_c = dx_down.reshape(C, S).sum(axis=1)
        dx_c = dx.reshape(C, S).sum(axis=1)
        dva_c = dva.reshape(C, S).sum(axis=1)
        x_c = self.x.reshape(C, S).sum(axis=1)
        by_country = [{
            "iso3": self.countries[i], "d_output": float(dx_c[i]), "d_va": float(dva_c[i]),
            "pct_output": float(100 * dx_c[i] / x_c[i]) if x_c[i] > 0 else 0.0,
            "upstream": float(up_c[i]), "downstream": float(dn_c[i]),
        } for i in range(C)]
        by_country.sort(key=lambda r: r["d_output"])
        dx_s = dx.reshape(C, S).sum(axis=0)
        dva_s = dva.reshape(C, S).sum(axis=0)
        by_sector = [{"code": self.sectors[s], "d_output": float(dx_s[s]), "d_va": float(dva_s[s])}
                     for s in range(S)]
        by_sector.sort(key=lambda r: r["d_output"])
        order = np.argsort(-np.abs(dx))[:top_rows]
        rows = [{
            "iso3": self.countries[self.country_of[i]], "sector_code": self.sectors[self.sector_of[i]],
            "d_output": float(dx[i]),
            "pct_output": float(100 * dx[i] / self.x[i]) if self.x[i] > 0 else 0.0,
        } for i in order if dx[i] != 0]
        total = float(dx.sum())
        return {
            "summary": {"d_output": total, "d_va": float(dva.sum()),
                        "pct_world_output": 100.0 * total / world_x},
            "band": {"low": float(band[0]), "central": float(band[1]), "high": float(band[2])},
            "by_country": by_country, "by_sector": by_sector, "top_rows": rows,
            "edges": self.edge_changes(dx, dflow, recs, top_edges),
        }

    # ---- shocks --------------------------------------------------------
    def demand_drop(self, country: str, sectors, pct: float) -> dict:
        c = self.country_index(country)
        s = self.sector_indices(sectors)
        rows = self.rows(np.arange(self.C), s)
        df = np.zeros(self.n)
        df[rows] = -pct * self.F[rows, c]
        dx_up = self.L @ df
        dflow = np.zeros((self.C, self.C))
        dfr = df.reshape(self.C, self.S).sum(axis=1)
        dflow[:, c] = dfr
        dflow[c, c] = 0.0
        total = float(dx_up.sum())
        return self.summarize(dx_up, np.zeros(self.n), (total, total, total), dflow, [])

    def export_ban(self, exporter: str, sectors, destinations, pct: float,
                   phi=(0.25, 0.5, 1.0)) -> dict:
        e = self.country_index(exporter)
        s = self.sector_indices(sectors)
        if destinations == "all":
            dests = np.array([i for i in range(self.C) if i != e], dtype=int)
        else:
            dests = np.array(sorted({self.country_index(d) for d in destinations} - {e}), dtype=int)
        if len(dests) == 0:
            raise ValueError("no destination economies left after excluding the exporter")
        cut = Cut(self.rows(e, s), dests, pct)
        return self._two_sided([cut], phi)

    def port_closure(self, country: str, share_export_pct: float, share_import_pct: float,
                     days: float, direction: str, maritime_share: float,
                     phi=(0.25, 0.5, 1.0), maritime_band: float = 0.1) -> dict:
        c = self.country_index(country)
        goods = self.goods_indices()
        others = np.array([i for i in range(self.C) if i != c], dtype=int)

        def cuts_for(ms: float) -> list[Cut]:
            ms = min(max(ms, 0.0), 1.0)
            tx = min(max(share_export_pct / 100.0 * days / 365.0 * ms, 0.0), 1.0)
            tm = min(max(share_import_pct / 100.0 * days / 365.0 * ms, 0.0), 1.0)
            cuts = []
            if direction in ("both", "exports") and tx > 0:
                cuts.append(Cut(self.rows(c, goods), others, tx))
            if direction in ("both", "imports") and tm > 0:
                cuts.append(Cut(self.rows(others, goods), np.array([c]), tm))
            return cuts

        central = cuts_for(maritime_share)
        if not central:
            raise ValueError("the port has no maritime share for the chosen direction, so nothing is closed")
        return self._two_sided(central, phi,
                               low_cuts=cuts_for(maritime_share - maritime_band),
                               high_cuts=cuts_for(maritime_share + maritime_band))

    def _two_sided(self, cuts, phi, low_cuts=None, high_cuts=None) -> dict:
        r_c = self.eval_cuts(cuts)
        full_c = self.downstream(r_c["d_lost"])
        dn_c = phi[1] * full_c
        low_cuts = cuts if low_cuts is None else low_cuts
        high_cuts = cuts if high_cuts is None else high_cuts
        if low_cuts is cuts:
            r_l, full_l = r_c, full_c
        else:
            r_l = self.eval_cuts(low_cuts) if low_cuts else {"dx_up": np.zeros(self.n), "d_lost": np.zeros(self.n)}
            full_l = self.downstream(r_l["d_lost"])
        if high_cuts is cuts:
            r_h, full_h = r_c, full_c
        else:
            r_h = self.eval_cuts(high_cuts) if high_cuts else {"dx_up": np.zeros(self.n), "d_lost": np.zeros(self.n)}
            full_h = self.downstream(r_h["d_lost"])
        band = (float(r_l["dx_up"].sum() + phi[0] * full_l.sum()),
                float(r_c["dx_up"].sum() + dn_c.sum()),
                float(r_h["dx_up"].sum() + phi[2] * full_h.sum()))
        return self.summarize(r_c["dx_up"], dn_c, band, r_c["dflow"], r_c["recs"])
