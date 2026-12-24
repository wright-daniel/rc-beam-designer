"""
shaking.py

How a building shakes by itself: its natural ways of swaying and twisting, and
how strongly an earthquake sets off each one (response spectrum method).

IS 1893 Part 1:2016
- Needed for every building except a regular one lower than 15 m in zone II
  (Cl. 7.7.1).
- Enough ways of shaking to move 90% of the weight, each way (Cl. 7.7.5.2).
- Each has its own force from the spectrum (Cl. 6.4.2), and they are put
  together by the CQC rule with 5% damping (Cl. 7.7.5.3).
- When the push at the base comes out below the one of the static method,
  everything is raised to it (Cl. 7.7.3). Movements are raised too, although
  Cl. 7.11.1.2 does not ask for it, which is on the safe side.

Each floor is one stiff plate with its weight at the columns. It moves along x,
along y and turns.

Units: kN, m, s.
"""

from __future__ import annotations

import math

GRAVITY = 9.81
DAMPING = 0.05
ENOUGH = 0.97  # more than the 90% asked for: the small ones reach the top floors
LOW = 15.0  # m


def needed(zone: str, height: float, regular: bool) -> bool:
    return zone != "II" or height >= LOW or not regular


def eigen(a: list[list[float]]) -> tuple[list[float], list[list[float]]]:
    """Values and vectors (as rows) of a symmetric matrix, by Jacobi's turns."""
    n = len(a)
    a = [row[:] for row in a]
    v = [[1.0 if r == c else 0.0 for c in range(n)] for r in range(n)]
    size = sum(x * x for row in a for x in row)
    for _ in range(30):
        if sum(a[p][q] ** 2 for p in range(n) for q in range(p)) <= 1e-22 * size:
            break
        for p in range(n):
            for q in range(p + 1, n):
                x = a[p][q]
                if x * x <= 1e-26 * abs(a[p][p] * a[q][q]):
                    continue
                theta = (a[q][q] - a[p][p]) / (2 * x)
                t = (1.0 if theta >= 0 else -1.0) / (abs(theta) + math.sqrt(theta * theta + 1))
                c = 1 / math.sqrt(t * t + 1)
                s = t * c
                pp, qq = a[p][p] - t * x, a[q][q] + t * x
                rp, rq = a[p], a[q]
                a[p], a[q] = [c * g - s * h for g, h in zip(rp, rq)], [s * g + c * h for g, h in zip(rp, rq)]
                for r, (g, h) in enumerate(zip(a[p], a[q])):
                    a[r][p], a[r][q] = g, h
                a[p][p], a[q][q], a[p][q], a[q][p] = pp, qq, 0.0, 0.0
                v[p], v[q] = [c * g - s * h for g, h in zip(v[p], v[q])], [s * g + c * h for g, h in zip(v[p], v[q])]
    return [a[k][k] for k in range(n)], v


def modes(full: list[list[float]], weight: list[float], centre: list[list[float]], round_it: list[float]) -> list[dict]:
    """The ways of shaking, slowest first, until enough of the weight moves both ways.

    full: stiffness of the floors, 3 rows each: along x, along y, turn, all about the corner of the plan.
    round_it: how the weight of a floor resists turning about its own centre, kN.m2.
    Each: period, shape (moves of the floors as in full), pull and share of the weight for x and y, soft (weight over stiffness),
    turns (how much of it is twisting, 0 to 1).
    """
    n = len(full)
    root = [1 / math.sqrt(m) for w, i in zip(weight, round_it) for m in (w, w, i)]
    # From moves at the centre of the weight to moves at the corner: ux = u + turn cy, uy = v - turn cx.
    k = [row[:] for row in full]
    for f, (cx, cy) in enumerate(centre):
        for row in k:
            row[3 * f + 2] += cy * row[3 * f] - cx * row[3 * f + 1]
    for f, (cx, cy) in enumerate(centre):
        k[3 * f + 2] = [t + cy * x - cx * y for x, y, t in zip(k[3 * f], k[3 * f + 1], k[3 * f + 2])]
    values, vectors = eigen([[root[r] * k[r][c] * root[c] for c in range(n)] for r in range(n)])
    total, out, got = sum(weight), [], [0.0, 0.0]
    for value, vector in sorted(zip(values, vectors), key=lambda one: one[0]):
        shape = [x * r for x, r in zip(vector, root)]
        pull = [sum(w * shape[3 * f + way] for f, w in enumerate(weight)) for way in (0, 1)]
        share = [p * p / total for p in pull]
        corner = []
        for f, (cx, cy) in enumerate(centre):
            u, w, t = shape[3 * f:3 * f + 3]
            corner += [u + t * cy, w - t * cx, t]
        out.append({"period": 2 * math.pi / math.sqrt(value * GRAVITY), "soft": 1 / value, "shape": corner, "own": shape, "pull": pull, "share": share, "turns": sum(x * x for x in vector[2::3])})
        got = [g + s for g, s in zip(got, share)]
        if min(got) >= ENOUGH:
            break
    return out


def spectrum(period: float, corner: float, k: float) -> float:
    """Sa/g for one way of shaking, Cl. 6.4.2 (b)."""
    return 1 + 15 * period if period < 0.1 else 2.5 if period <= corner else k / min(period, 4.0)


def alike(one: float, two: float) -> float:
    """How much two ways of shaking with these periods peak together, 0 to 1 (Cl. 7.7.5.3)."""
    b = one / two
    z = DAMPING ** 2
    return 8 * z * (1 + b) * b ** 1.5 / ((1 - b * b) ** 2 + 4 * z * b * (1 + b) ** 2)


def together(parts: list[list[float]], periods: list[float]) -> list[float]:
    """The likely peak of each value. parts: the values in each way of shaking."""
    pairs = [(i, j, (1 if i == j else 2) * alike(periods[i], periods[j])) for i in range(len(parts)) for j in range(i + 1)]
    sums = [0.0] * len(parts[0])
    for i, j, r in pairs:
        if r > 1e-4:
            sums = [s + r * x * y for s, x, y in zip(sums, parts[i], parts[j])]
    return [math.sqrt(max(s, 0.0)) for s in sums]
