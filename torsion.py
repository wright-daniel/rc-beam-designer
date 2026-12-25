"""
torsion.py

Beams that are twisted as well as bent, IS 456:2000 Cl. 41 (skew-bending
method, b is the web width of a flanged beam):

- Equivalent shear, Cl. 41.3.1: Ve = Vu + 1.6 Tu / b. It replaces Vu in the
  shear stress checks.
- Equivalent moment, Cl. 41.4.2: Me1 = Mu + Mt with Mt = Tu (1 + D/b) / 1.7.
  The main steel is designed for Me1, also where tau_ve <= tau_c, which the
  code does not ask for and is on the safe side.
- Where Mt > Mu, steel on the opposite face for Me2 = Mt - Mu (Cl. 41.4.2.1).
- Closed stirrups, Cl. 41.4.3:
      Asv / sv >= Tu / (b1 d1 0.87 fy) + Vu / (2.5 d1 0.87 fy)
  with b1, d1 between the centres of the corner bars. Only the two outer
  legs are counted here. Spacing limits: Cl. 26.5.1.7(a).
- Bars along the side faces when the depth is over 450 mm, Cl. 26.5.1.7(b).

The formulas take Mu, Vu and Tu acting at the same section. When the design
starts from loads the largest values are used together, and the opposite
face is designed for all of Mt, because Tu is largest at a support where the
span moment is small or zero.
"""

from __future__ import annotations

import math
from typing import Any

from reinforcement_optimizer import select_beam_bars_with_layers

SIDE_FACE_DEPTH_TORSION = 450  # mm
CORNER_BAR_DIA = 12            # mm, smallest corner bar assumed
TORSION_FLEXURE_KEYS = {"torsionOppositeSteel"}


def equivalent_forces(inputs: dict[str, Any]) -> dict[str, Any] | None:
    """Moments in kN.m, shear in kN. None without torsion."""
    tu = inputs.get("tu")
    if not tu:
        return None
    b, D = inputs["b"], inputs["D"]
    mu, vu = inputs["mu"], inputs.get("vu") or 0.0
    mt = tu * (1 + D / b) / 1.7
    reverse = mt if inputs.get("_fullReverseTorsion") else max(mt - mu, 0.0)
    return {"tu": tu, "mu": mu, "vu": vu, "mt": mt, "me1": mu + mt, "me2": reverse,
            "ve": vu + 1.6 * tu * 1000 / b, "fullReverse": bool(inputs.get("_fullReverseTorsion"))}


def _capacity(area: float, b: float, d: float, fck: float, fy: float, xu_ratio: float) -> float:
    """Annex G-1.1 moment of resistance (kN.m) of singly reinforced steel;
    beyond the balanced area extra steel adds nothing."""
    xu_lim = xu_ratio * d
    if 0.87 * fy * area > 0.36 * fck * b * xu_lim:
        return 0.36 * fck * b * xu_lim * (d - 0.42 * xu_lim) / 1e6
    return 0.87 * fy * area * d * (1 - area * fy / (b * d * fck)) / 1e6


def add_opposite_steel(inputs: dict[str, Any], result: dict[str, Any], xu_ratio: float) -> None:
    """Steel on the face away from the main bars for Me2. Raises compression
    bars that are already there, or adds result["topBars"]."""
    tor = result["torsion"]
    if tor["me2"] <= 0:
        return
    b, D, cover, fck, fy = (inputs[k] for k in ("b", "D", "cover", "fck", "fy"))
    stirrup_dia = inputs.get("stirrupDia") or 8

    def depth(sel):
        return sel.get("effectiveDepthProvided") or D - cover - stirrup_dia - sel["diameter"] / 2

    def strength(sel):
        return _capacity(sel["totalArea"], b, depth(sel), fck, fy, xu_ratio) if sel and sel.get("fits") else 0.0

    key = "compressionBars" if (result.get("compressionBars") or {}).get("fits") else "topBars"
    sel = result.get(key)
    if strength(sel) < tor["me2"]:
        d = D - cover - stirrup_dia - 10
        k = 4.6 * tor["me2"] * 1e6 / (fck * b * d * d)
        area = 0.5 * fck / fy * (1 - math.sqrt(1 - k)) * b * d if k < 1 else 0.04 * b * D
        # IS 456 Cl. 26.5.1.1 minimum, and at least two corner bars.
        area = max(area, 0.85 * b * d / fy, 2 * math.pi / 4 * CORNER_BAR_DIA ** 2,
                   sel["totalArea"] if sel and sel.get("fits") else 0)
        for _ in range(8):
            sel = select_beam_bars_with_layers(area, b, D, cover, stirrup_dia, max_clear_gap=75000 / fy,
                                               max_dia=inputs.get("maxBarDia"))
            if not sel.get("fits") or strength(sel) >= tor["me2"]:
                break
            area = max(area * 1.05, sel["totalArea"] * 1.01)
        sel["role"] = "Torsion, opposite face"
        sel["selectionNote"] = f"Opposite-face bars designed for Me2 = {tor['me2']:.1f} kN\u00b7m from twisting."
        result[key] = sel
        check = result["checks"].get("providedCompressionSteel")
        if key == "compressionBars" and check and sel.get("fits"):  # same bars, now larger
            check.update(name=f"Provided Compression Steel ({sel['notation']})", provided=sel["totalArea"])
    fits = bool(sel and sel.get("fits"))
    cap = strength(sel)
    result["checks"]["torsionOppositeSteel"] = {
        "name": "Opposite-face steel for twisting, Me2 \u2264 Mu,R (Cl. 41.4.2.1)", "shortName": "Opposite-face steel",
        "required": tor["me2"], "provided": cap if fits else None,
        "status": "SAFE" if fits and cap >= tor["me2"] * (1 - 1e-9) else "UNSAFE", "unit": "kN\u00b7m", "comparator": "\u2264",
        "note": f"Bars {sel['notation']}." if fits else "No bar arrangement fits. Increase the section.",
    }


def stirrup_requirements(inputs: dict[str, Any], result: dict[str, Any], fyv: float) -> dict[str, Any]:
    """Core sizes and the spacing (mm) from Cl. 41.4.3 and 26.5.1.7(a)."""
    b, D, cover = inputs["b"], inputs["D"], inputs["cover"]
    phi = inputs.get("stirrupDia") or 8
    tor = result["torsion"]

    def dia(sel):
        return sel["diameter"] if sel and sel.get("fits") else CORNER_BAR_DIA
    main = dia(result.get("tensionBars"))
    other = dia(result.get("compressionBars") or result.get("topBars"))
    b1 = b - 2 * (cover + phi) - max(main, other)
    d1 = D - 2 * (cover + phi) - (main + other) / 2
    x1, y1 = b - 2 * cover - phi, D - 2 * cover - phi
    asv = 2 * math.pi / 4 * phi ** 2
    per_mm = tor["tu"] * 1e6 / (b1 * d1 * 0.87 * fyv) + tor["vu"] * 1e3 / (2.5 * d1 * 0.87 * fyv)
    return {"b1": b1, "d1": d1, "x1": x1, "y1": y1, "asvOuter": asv, "asvPerMm": per_mm,
            "spacingStrength": asv / per_mm, "spacingLimit": min(x1, (x1 + y1) / 4, 300)}
