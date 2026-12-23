"""
beam_analysis.py

Bending moment and shear for a span that carries point loads as well as an
even load. All loads here are factored; units kN, kN/m, m.

- Simply supported and cantilever: statics.
- Continuous: the coefficients of IS 456 Tables 12 and 13 hold for even
  loads only, so the beam is analysed elastically (three-moment equation) as
  five equal spans that all carry the same loads. The live load is tried on
  every combination of spans, which includes the arrangements of Cl. 22.4.1.
  Off-centre point loads are tried in the same place in every span, and
  mirrored in every second span.
"""

from __future__ import annotations

from itertools import product
from typing import Any

SPANS = 5
Point = tuple[float, float]  # (load kN, distance from the left support m)


def _free_shear_left(w: float, pts: list[Point], L: float) -> float:
    return w * L / 2 + sum(p * (L - a) / L for p, a in pts)


def moment_at(x: float, v_left: float, m_left: float, w: float, pts: list[Point]) -> float:
    return m_left + v_left * x - w * x * x / 2 - sum(p * (x - a) for p, a in pts if a < x)


def peak_sagging(w: float, pts: list[Point], L: float, m_left: float = 0.0, m_right: float = 0.0) -> tuple[float, float]:
    """(largest sagging moment, where). It is at a point load, or between two
    of them where the shear passes zero."""
    v0 = _free_shear_left(w, pts, L) + (m_right - m_left) / L
    stops = [0.0] + sorted(a for _, a in pts) + [L]
    xs = list(stops)
    if w > 0:
        for x1, x2 in zip(stops, stops[1:]):
            x = (v0 - sum(p for p, a in pts if a <= x1 and a > 0)) / w
            if x1 < x < x2:
                xs.append(x)
    return max((moment_at(x, v0, m_left, w, pts), x) for x in xs)


def simply_supported(w: float, pts: list[Point], L: float) -> dict[str, float]:
    ra = _free_shear_left(w, pts, L)
    rb = w * L + sum(p for p, _ in pts) - ra
    m, x = peak_sagging(w, pts, L)
    return {"ra": ra, "rb": rb, "mu": m, "x": x, "vu": max(ra, rb)}


def cantilever(w: float, pts: list[Point], L: float) -> dict[str, float]:
    """Point distances are from the support."""
    return {"mu": w * L * L / 2 + sum(p * a for p, a in pts), "vu": w * L + sum(p for p, _ in pts)}


def _support_moments(spans: list[tuple[float, list[Point]]], L: float) -> list[float]:
    """Moments at the supports of equal spans, ends pinned (sagging positive)."""
    n = len(spans)

    def right_term(w, pts):  # effect at the span's right support
        return w * L ** 3 / 4 + sum(p * a * (L * L - a * a) / L for p, a in pts)

    def left_term(w, pts):
        return w * L ** 3 / 4 + sum(p * (L - a) * (L * L - (L - a) ** 2) / L for p, a in pts)

    rhs = [-(right_term(*spans[i]) + left_term(*spans[i + 1])) for i in range(n - 1)]
    # Tridiagonal: L, 4L, L
    diag = [4 * L] * (n - 1)
    for i in range(1, n - 1):
        f = L / diag[i - 1]
        diag[i] -= f * L
        rhs[i] -= f * rhs[i - 1]
    m = [0.0] * (n - 1)
    for i in reversed(range(n - 1)):
        m[i] = (rhs[i] - (L * m[i + 1] if i + 1 < n - 1 else 0.0)) / diag[i]
    return [0.0] + m + [0.0]


def _live_patterns() -> list[tuple[bool, ...]]:
    return list(product((True, False), repeat=SPANS))


def continuous(wd: float, wl: float, pts_dead: list[Point], pts_live: list[Point], L: float, position: str,
               top_bar_moment: float = 0.0) -> dict[str, float]:
    """Largest sagging and hogging moment, shear, and how far hogging above
    top_bar_moment reaches from a support. position "end": distances are from
    the outer support. "interior": the worst of the inner spans."""
    targets = [0] if position == "end" else list(range(1, SPANS - 1))
    sag = hog = shear = reach = 0.0

    def flip(pts):
        return [(p, L - a) for p, a in pts]

    for mirror in ((False, True) if pts_dead or pts_live else (False,)):
        for live in _live_patterns():
            spans = []
            for i in range(SPANS):
                pd, pl = (flip(pts_dead), flip(pts_live)) if mirror and i % 2 else (pts_dead, pts_live)
                spans.append((wd + (wl if live[i] else 0.0), pd + (pl if live[i] else [])))
            m = _support_moments(spans, L)
            for i in targets:
                w, pts = spans[i]
                v0 = _free_shear_left(w, pts, L) + (m[i + 1] - m[i]) / L
                vr = w * L + sum(p for p, _ in pts) - v0
                sag = max(sag, peak_sagging(w, pts, L, m[i], m[i + 1])[0])
                hog = max(hog, -m[i], -m[i + 1])
                shear = max(shear, abs(v0), abs(vr))
                steps = 200
                for k in range(steps + 1):
                    x = L * k / steps
                    if moment_at(x, v0, m[i], w, pts) < -top_bar_moment - 1e-9:
                        # distance to the support it belongs to
                        reach = max(reach, min(x if i > 0 else L, L - x))
    return {"muSagging": sag, "muHogging": hog, "vu": shear, "hogReach": min(reach + L / 200, L / 2)}


def free_shear(w: float, pts: list[Point], L: float) -> float:
    """Largest end shear of the span taken as simply supported."""
    r = simply_supported(w, pts, L)
    return r["vu"]


def split_points(points: list[dict[str, Any]], factor: float) -> tuple[list[Point], list[Point]]:
    dead = [(factor * (p.get("dead") or 0.0), p["at"]) for p in points if p.get("dead")]
    live = [(factor * (p.get("live") or 0.0), p["at"]) for p in points if p.get("live")]
    return dead, live
