"""
column_section.py

Strength of a reinforced concrete column section under axial load and
bending, IS 456:2000 Cl. 38.1 and 39.

The strain is linear over the depth. With the neutral axis inside the
section the most squeezed edge is at 0.0035; outside it, the strain at 3/7 of
the depth from that edge is 0.002 (Cl. 39.1). Concrete follows the parabola
and rectangle of Fig. 21 with a design peak of 0.446 fck. Steel follows
Fig. 23. Concrete pushed out by a bar in compression is deducted.

Units: N, mm; results in kN and kN.m. Compression is positive.
"""

from __future__ import annotations

import math
from functools import lru_cache

ES = 200000.0
PEAK = 0.446
STRIPS = 60
# Neutral axis depths, x section depth
_AXES = (.08, .12, .16, .2, .25, .3, .35, .4, .45, .5, .55, .6, .65, .7, .75, .8, .85, .9, .95, 1.0, 1.05, 1.1, 1.2, 1.35, 1.6, 2.0, 3.0, 6.0)
# Cold-worked bars, Fig. 23A: (share of the design yield stress, inelastic strain)
_CURVE = ((0.80, 0.0), (0.85, 0.0001), (0.90, 0.0003), (0.95, 0.0007), (0.975, 0.0010), (1.0, 0.0020))


@lru_cache(maxsize=16)
def _steel_points(fy: float) -> tuple[tuple[float, float], ...]:
    fd = fy / 1.15
    if fy <= 250:
        return ((0.0, 0.0), (fd / ES, fd))
    return ((0.0, 0.0),) + tuple((share * fd / ES + extra, share * fd) for share, extra in _CURVE)


def steel_stress(strain: float, fy: float) -> float:
    pts = _steel_points(fy)
    e = abs(strain)
    out = pts[-1][1]
    for (e1, f1), (e2, f2) in zip(pts, pts[1:]):
        if e <= e2:
            out = f1 + (f2 - f1) * (e - e1) / (e2 - e1)
            break
    return math.copysign(out, strain)


def concrete_stress(strain: float, fck: float) -> float:
    if strain <= 0:
        return 0.0
    r = min(strain / 0.002, 1.0)
    return PEAK * fck * (2 * r - r * r)


def strain_at(y: float, xu: float, D: float) -> float:
    """y is measured from the most squeezed edge."""
    if xu <= D:
        return 0.0035 * (1 - y / xu)
    return 0.002 * (xu - y) / (xu - 3 * D / 7)


@lru_cache(maxsize=4096)
def _concrete(shape: str, width: float, D: float, fck: float) -> tuple[tuple[float, float], ...]:
    """(force, moment about mid-depth) of the concrete for each axis depth."""
    out = []
    for k in _AXES:
        xu = k * D
        depth = min(xu, D)
        h = depth / STRIPS
        force = moment = 0.0
        for n in range(STRIPS):
            y = (n + 0.5) * h
            w = width if shape == "rect" else 2 * math.sqrt(max((D / 2) ** 2 - (D / 2 - y) ** 2, 0.0))
            f = concrete_stress(strain_at(y, xu, D), fck) * w * h
            force += f
            moment += f * (D / 2 - y)
        out.append((force, moment))
    return tuple(out)


def interaction(shape: str, width: float, D: float, layers: list[tuple[float, float]], fck: float, fy: float) -> list[tuple[float, float]]:
    """(axial kN, moment kN.m) from pure tension to pure compression.
    layers: (depth from the squeezed edge, steel area)."""
    return list(_interaction(shape, width, D, tuple(tuple(x) for x in layers), fck, fy))


@lru_cache(maxsize=4096)
def _interaction(shape: str, width: float, D: float, layers: tuple[tuple[float, float], ...], fck: float, fy: float) -> tuple[tuple[float, float], ...]:
    total = sum(a for _, a in layers)
    pts = [(-total * fy / 1.15 / 1e3, 0.0)]
    for k, (fc, mc) in zip(_AXES, _concrete(shape, width, D, fck)):
        xu = k * D
        p, m = fc, mc
        for y, a in layers:
            e = strain_at(y, xu, D)
            f = (steel_stress(e, fy) - concrete_stress(e, fck)) * a
            p += f
            m += f * (D / 2 - y)
        pts.append((p / 1e3, m / 1e6))
    gross = width * D if shape == "rect" else math.pi / 4 * D * D
    pts.append(((PEAK * fck * (gross - total) + steel_stress(0.002, fy) * total) / 1e3, 0.0))
    return tuple(pts)


def moment_at(curve: list[tuple[float, float]], pu: float) -> float | None:
    """Moment strength at this axial load; None if the load alone is too much."""
    best = None
    for (p1, m1), (p2, m2) in zip(curve, curve[1:]):
        if min(p1, p2) <= pu <= max(p1, p2):
            m = m1 if p1 == p2 else m1 + (m2 - m1) * (pu - p1) / (p2 - p1)
            best = m if best is None else min(best, m)
    return best


def balanced_load(shape, width, D, layers, fck, fy) -> float:
    """Pb, Cl. 39.7.1.1: concrete at 0.0035 with the outer tension steel at
    a strain of 0.002."""
    d = max(y for y, _ in layers)
    xu = d * 0.0035 / 0.0055
    h = xu / STRIPS
    p = 0.0
    for n in range(STRIPS):
        y = (n + 0.5) * h
        w = width if shape == "rect" else 2 * math.sqrt(max((D / 2) ** 2 - (D / 2 - y) ** 2, 0.0))
        p += concrete_stress(strain_at(y, xu, D), fck) * w * h
    for y, a in layers:
        e = strain_at(y, xu, D)
        p += (steel_stress(e, fy) - concrete_stress(e, fck)) * a
    return p / 1e3


def pure_axial(gross: float, steel: float, fck: float, fy: float) -> float:
    """Puz, Cl. 39.6 (kN)."""
    return (0.45 * fck * (gross - steel) + 0.75 * fy * steel) / 1e3
