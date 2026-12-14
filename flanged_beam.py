"""
flanged_beam.py

Flanged (T and L) beams per IS 456:2000, for sagging moment where the slab
acts as the compression flange.

- Effective flange width, Cl. 23.1.2 (a) and (b):
      T-beam: bf = l0/6 + bw + 6 Df
      L-beam: bf = l0/12 + bw + 3 Df
  with l0 the distance between points of zero moment, taken as the span for
  a simply supported beam and 0.7 x span for a continuous one. The result
  is capped at the actual width available when the caller gives it (bw plus
  half the clear distance to the next beam on each flanged side).
- Flexure, Annex G-2.2. With the neutral axis in the flange (xu <= Df) the
  section acts as a rectangle of width bf. Below the flange:
      Mu = 0.36 fck bw xu (d - 0.42 xu) + 0.45 fck (bf - bw) yf (d - yf/2)
  where yf = Df when Df/d <= 0.2, else 0.15 xu + 0.65 Df (not more than Df).
  At xu = xu,max this gives Mu,lim.

The web width bw is the input "b". Everything that depends on the web
(bar spacing, shear, minimum steel, IS 13920 limits) keeps using it.

A cantilever has hogging moment, so the slab is in tension and the beam is
designed as a rectangle of width bw. The caller is told so.
"""

from __future__ import annotations

from typing import Any

FLANGED_TYPES = ("T", "L")


def is_flanged(input_dict: dict[str, Any]) -> bool:
    return (input_dict.get("sectionType") or "rectangular") in FLANGED_TYPES


def flange_geometry(input_dict: dict[str, Any]) -> dict[str, Any] | None:
    """Effective flange for the input, or None when the section acts as a
    rectangle (rectangular input, or a flanged beam in hogging)."""
    if not is_flanged(input_dict):
        return None
    kind = input_dict["sectionType"]
    bw = input_dict["b"]
    Df = input_dict["Df"]
    span = input_dict.get("span")
    support = input_dict.get("supportType") or "simply_supported"
    bf_actual = input_dict.get("bf")

    if support == "cantilever":
        return None

    geo: dict[str, Any] = {"type": kind, "bw": bw, "Df": Df, "bfActual": bf_actual}
    if span:
        l0 = span * 1000 * (0.7 if support == "continuous" else 1.0)
        if kind == "T":
            bf_code = l0 / 6 + bw + 6 * Df
            formula = "l0/6 + bw + 6Df"
        else:
            bf_code = l0 / 12 + bw + 3 * Df
            formula = "l0/12 + bw + 3Df"
        geo.update(l0=l0, bfCode=bf_code, formula=formula)
        bf = min(bf_code, bf_actual) if bf_actual else bf_code
        geo["governs"] = "actual" if bf_actual and bf_actual < bf_code else "code"
    else:
        bf = bf_actual
        geo.update(l0=None, bfCode=None, formula=None, governs="actual")
    geo["bf"] = max(bf, bw)
    return geo


def flanged_note(input_dict: dict[str, Any]) -> str | None:
    if is_flanged(input_dict) and (input_dict.get("supportType") == "cantilever"):
        return ("Cantilever: the moment is hogging, so the slab is in tension and the beam "
                "is designed as a rectangle of web width bw.")
    return None


def _yf(geo: dict[str, Any], d: float, xu: float) -> float:
    Df = geo["Df"]
    if Df / d <= 0.2:
        return Df
    return min(0.15 * xu + 0.65 * Df, Df)


def _web_form(geo, fck, d, xu):
    """(force N, moment N.mm about the tension steel) for xu > Df."""
    bw, bf = geo["bw"], geo["bf"]
    yf = _yf(geo, d, xu)
    c_web = 0.36 * fck * bw * xu
    c_fl = 0.45 * fck * (bf - bw) * yf
    m = c_web * (d - 0.42 * xu) + c_fl * (d - yf / 2)
    return c_web + c_fl, m


def concrete_block(geo: dict[str, Any], fck: float, d: float, xu: float) -> tuple[float, float]:
    """Concrete compression (force N, moment N.mm about tension steel) at
    neutral-axis depth xu."""
    if xu <= geo["Df"]:
        c = 0.36 * fck * geo["bf"] * xu
        return c, c * (d - 0.42 * xu)
    return _web_form(geo, fck, d, xu)


def limiting(geo: dict[str, Any], fck: float, d: float, xu_max: float) -> tuple[float, float]:
    """(C_lim N, Mu,lim N.mm) at xu = xu,max."""
    return concrete_block(geo, fck, d, xu_max)


def solve_for_moment(geo: dict[str, Any], fck: float, d: float, xu_max: float, mu_nmm: float):
    """Neutral axis and concrete force that resist mu_nmm (<= Mu,lim).
    Returns (xu, force N). Where the moment falls in the small step that the
    Annex G formula has at xu = Df, the flanged lever arm at Df is used and
    xu is reported as Df."""
    Df = geo["Df"]
    if Df >= xu_max:
        return _bisect(lambda x: concrete_block(geo, fck, d, x)[1], 0.0, xu_max, mu_nmm, geo, fck, d)
    c_df, m_df = concrete_block(geo, fck, d, Df)
    if mu_nmm <= m_df:
        return _bisect(lambda x: concrete_block(geo, fck, d, x)[1], 0.0, Df, mu_nmm, geo, fck, d)
    c_plus, m_plus = _web_form(geo, fck, d, Df)
    if mu_nmm <= m_plus:
        lever = m_plus / c_plus
        return Df, mu_nmm / lever
    return _bisect(lambda x: _web_form(geo, fck, d, x)[1], Df, xu_max, mu_nmm, geo, fck, d)


def _bisect(fn, lo, hi, target, geo, fck, d):
    for _ in range(80):
        mid = (lo + hi) / 2
        if fn(mid) < target:
            lo = mid
        else:
            hi = mid
    xu = hi
    return xu, concrete_block(geo, fck, d, xu)[0]


def solve_for_force(geo: dict[str, Any], fck: float, d: float, force: float):
    """Neutral axis and concrete moment for a given compression force
    (provided steel). Returns (xu, moment N.mm). Not capped at xu,max."""
    Df = geo["Df"]
    c_df, _ = concrete_block(geo, fck, d, Df)
    if force <= c_df:
        xu = force / (0.36 * fck * geo["bf"])
        return xu, force * (d - 0.42 * xu)
    c_plus, m_plus = _web_form(geo, fck, d, Df)
    if force <= c_plus:
        return Df, force * (m_plus / c_plus)
    lo, hi = Df, max(d, Df) * 4
    for _ in range(100):
        mid = (lo + hi) / 2
        if _web_form(geo, fck, d, mid)[0] < force:
            lo = mid
        else:
            hi = mid
    xu = hi
    return xu, _web_form(geo, fck, d, xu)[1]


def deflection_factor(geo: dict[str, Any]) -> float:
    """IS 456 Cl. 23.2.1(e): flanged beams' basic L/d is reduced, by 0.8 at
    bw/bf <= 0.3, rising linearly to 1.0 at bw/bf = 1."""
    r = geo["bw"] / geo["bf"]
    if r <= 0.3:
        return 0.8
    if r >= 1.0:
        return 1.0
    return 0.8 + (r - 0.3) * (0.2 / 0.7)
