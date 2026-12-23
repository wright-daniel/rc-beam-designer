"""
crack_width.py

Surface crack width at the tension face, IS 456:2000 Annex F:

    wcr = 3 acr em / (1 + 2 (acr - Cmin) / (h - x))
    em  = e1 - b (h - x)(a - x) / (3 Es As (d - x)),  a = h at the face

under the service moment, with an elastic cracked section. The concrete
modulus is half of 5000 sqrt(fck), as Annex F asks.

Limits, Cl. 35.3.2: 0.3 mm in general; 0.2 mm is suggested where the concrete
is exposed to weather or moisture and 0.1 mm in severe surroundings or worse.
Cl. 43.1 takes the bar gaps of Cl. 26.3 as enough crack control in ordinary
members, so only the general 0.3 mm decides the verdict here. A width above
the tighter suggested value is reported as a warning.
"""

from __future__ import annotations

import math
from typing import Any

ES = 200000.0
GENERAL_LIMIT = 0.3
ADVISED = {"moderate": 0.2, "severe": 0.1, "very_severe": 0.1, "extreme": 0.1}


def neutral_axis(b: float, d: float, m_as: float, bw: float | None = None, df: float = 0.0) -> float:
    """Depth of the cracked neutral axis; b is the flange width if there is one."""
    x = (-m_as + math.sqrt(m_as * m_as + 2 * b * m_as * d)) / b
    if bw is None or x <= df:
        return x
    # Flange plus part of the web: bw x^2/2 + (b - bw) df (x - df/2) = m As (d - x)
    p = (b - bw) * df + m_as
    q = (b - bw) * df * df / 2 + m_as * d
    return (-p + math.sqrt(p * p + 2 * bw * q)) / bw


def crack_width(ms: float, b: float, h: float, d: float, area: float, dia: float, clear_cover: float, spacing: float,
                fck: float, edge: bool, bf: float | None = None, df: float = 0.0) -> dict[str, Any]:
    """ms in kN.m, the rest in mm and N/mm2. clear_cover is to the main bar,
    spacing centre to centre of the bars nearest the face. edge: the member
    has a corner there (a beam, not a slab)."""
    m = ES / (0.5 * 5000 * math.sqrt(fck))
    m_as = m * area
    bw = b if bf else None
    top = bf or b
    x = neutral_axis(top, d, m_as, bw, df)
    icr = top * x ** 3 / 3 + m_as * (d - x) ** 2
    if bw is not None and x > df:
        icr -= (top - bw) * (x - df) ** 3 / 3
    fs = m * ms * 1e6 * (d - x) / icr
    e1 = fs / ES * (h - x) / (d - x)
    stiffening = b * (h - x) ** 2 / (3 * ES * area * (d - x))
    em = max(e1 - stiffening, 0.0)
    centre = clear_cover + dia / 2
    acr = math.hypot(spacing / 2, centre) - dia / 2
    if edge:
        acr = max(acr, math.sqrt(2) * centre - dia / 2)
    w = 3 * acr * em / (1 + 2 * (acr - clear_cover) / (h - x))
    return {"ms": ms, "m": m, "x": x, "icr": icr, "fs": fs, "e1": e1, "stiffening": stiffening, "em": em, "acr": acr,
            "cmin": clear_cover, "spacing": spacing, "h": h, "d": d, "width": w}


def crack_check(r: dict[str, Any], exposure: str | None) -> dict[str, Any]:
    """Adds the limits to a crack_width() result and returns the check row."""
    r["limit"], r["advised"] = GENERAL_LIMIT, ADVISED.get(exposure or "", GENERAL_LIMIT)
    ok = r["width"] <= GENERAL_LIMIT * (1 + 1e-9)
    check = {
        "name": "Crack width at the tension face (Cl. 35.3.2, Annex F)", "shortName": "Crack width",
        "required": GENERAL_LIMIT, "provided": r["width"], "status": "SAFE" if ok else "DETAILING REQUIRED",
        "unit": "mm", "comparator": "\u2264",
        "note": f"Under everyday loads the steel stress is {r['fs']:.0f} N/mm\u00b2.",
    }
    if not ok:
        check["message"] = "Cracks may be too wide. Use more, smaller bars, or a little more steel."
    elif r["width"] > r["advised"]:
        check["message"] = advice(r)
    return check


def advice(r: dict[str, Any]) -> str:
    return (f"Within the general limit, but IS 456 suggests {r['advised']:g} mm for these surroundings and the estimate is "
            f"{r['width']:.2f} mm. Where rust or leaks matter, use more, smaller bars or extra steel.")


def add_beam_crack_check(inputs: dict[str, Any], result: dict[str, Any], mu: float) -> None:
    """mu is the factored moment used for the main steel (with twisting, Me1).
    Service moment = Mu / 1.5."""
    sel, ps = result.get("tensionBars"), result.get("providedSection") or {}
    if not (sel and sel.get("fits") and sel.get("layers") and ps.get("dProvided")):
        return
    layer = sel["layers"][0]
    clear = inputs["cover"] + (inputs.get("stirrupDia") or 8)
    b, dia = inputs["b"], layer["diameter"]
    spacing = (b - 2 * clear - dia) / max(layer["count"] - 1, 1)
    geo = result.get("flange")
    r = crack_width(mu / 1.5, b, inputs["D"], ps["dProvided"], sel["totalArea"], dia, clear, spacing, inputs["fck"],
                    edge=True, bf=geo["bf"] if geo else None, df=geo["Df"] if geo else 0.0)
    r["factoredMoment"] = mu
    result["crack"] = r
    result["checks"]["crackWidth"] = crack_check(r, inputs.get("exposure"))
