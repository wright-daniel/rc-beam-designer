"""
An independent check of flexural strength.

The engine uses the closed-form Annex G equations. Here the moment of
resistance of the bars it chose is worked out again a different way: strain
compatibility from IS 456 Cl. 38.1 (plane sections, 0.0035 at the top face,
the parabolic-rectangular concrete curve of Fig. 21 integrated in thin
strips, and the steel curves of Fig. 23). None of the engine's formulas or
tables is used, only its chosen bars and depths.
"""

import itertools
import math

import pytest

from beam_design import design_beam

ES = 200000.0


def steel_stress(eps, fy):
    """Design stress, Fig. 23A (cold-worked bars) or 23B (mild steel)."""
    sign, eps, fyd = math.copysign(1, eps), abs(eps), fy / 1.15
    if fy == 250:
        return sign * min(eps * ES, fyd)
    pts = [(0, 0)] + [(f * fyd / ES + p, f * fyd) for f, p in
                      ((0.8, 0), (0.85, 1e-4), (0.9, 3e-4), (0.95, 7e-4), (0.975, 1e-3), (1.0, 2e-3))]
    for (e1, s1), (e2, s2) in zip(pts, pts[1:]):
        if eps <= e2:
            return sign * (s1 + (s2 - s1) * (eps - e1) / (e2 - e1))
    return sign * fyd


def concrete_stress(eps, fck):
    if eps <= 0:
        return 0.0
    r = min(eps / 0.002, 1.0)
    return 0.67 * fck / 1.5 * (2 * r - r * r)


def moment_capacity(fck, fy, D, width_at, d, ast, dp, asc, strips=200):
    """kN.m about the tension steel, neutral axis by bisection."""
    def forces(xu):
        h = min(xu, D) / strips
        c = m = 0.0
        for i in range(strips):
            y = (i + 0.5) * h
            f = concrete_stress(0.0035 * (xu - y) / xu, fck) * width_at(y) * h
            c, m = c + f, m + f * (d - y)
        if asc:
            e = 0.0035 * (xu - dp) / xu
            f = asc * (steel_stress(e, fy) - concrete_stress(e, fck))
            c, m = c + f, m + f * (d - dp)
        return c, m, ast * steel_stress(0.0035 * (d - xu) / xu, fy)
    lo, hi = 1.0, d
    for _ in range(50):
        mid = (lo + hi) / 2
        c, _, t = forces(mid)
        lo, hi = (mid, hi) if c < t else (lo, mid)
    return forces(hi)[1] / 1e6


def cases():
    for b, D, fck, fy, k in itertools.product(
            (230, 300, 400), (400, 600, 750), (20, 25, 40), (250, 415, 500, 550), (0.4, 0.8, 1.2, 1.5)):
        mu_ref = 0.135 * fck * b * (D - 50) ** 2 / 1e6
        yield dict(b=b, D=D, cover=30, mainBarDia=20, fck=fck, fy=fy, mu=k * mu_ref)


def flexure_ok(result):
    ch = result["checks"]
    return all(ch.get(k, {}).get("status") == "SAFE" for k in ("momentCapacity", "neutralAxis"))


def ratio(inputs, result):
    ps = result["providedSection"]
    geo = result.get("flange")

    def width(y):
        return geo["bf"] if geo and y <= geo["Df"] else inputs["b"]
    exact = moment_capacity(inputs["fck"], inputs["fy"], inputs["D"], width, ps["dProvided"], ps["astProvided"],
                            ps["dPrimeProvided"] or 0, ps["ascProvided"])
    return exact, ps["muR"]


def test_rectangular_capacity_agrees_with_strain_compatibility():
    n = 0
    for inp in cases():
        r = design_beam(inp)
        if not flexure_ok(r):
            continue
        exact, engine = ratio(inp, r)
        assert exact >= inp["mu"] * 0.98, (inp, exact)
        assert engine <= exact * 1.03, (inp, engine, exact)
        n += 1
    assert n > 300


@pytest.mark.parametrize("Df", [100, 125, 150])
@pytest.mark.parametrize("k", [0.6, 1.2, 2.5, 4.0])
def test_flanged_capacity_agrees_with_strain_compatibility(Df, k):
    inp = dict(b=300, D=600, cover=30, mainBarDia=25, fck=25, fy=500, mu=k * 250, sectionType="T", Df=Df, bf=1500)
    r = design_beam(inp)
    assert flexure_ok(r)
    exact, engine = ratio(inp, r)
    assert exact >= inp["mu"] * 0.98
    assert engine <= exact * 1.03
