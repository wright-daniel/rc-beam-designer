"""
beam_loads.py

Design a beam from its loads instead of a given Mu and Vu.

The caller gives the span, the support condition and uniformly distributed
characteristic loads (kN/m): dead load (finishes, walls, slab share) and live
load. The beam's own weight is added unless switched off. Factored loads use
1.5 (DL + LL), IS 456 Table 18.

Design forces
- Simply supported: Mu = wL^2/8 at mid-span, Vu = wL/2.
- Cantilever: Mu = wL^2/2 (hogging, at the support), Vu = wL.
- Continuous (IS 456 Cl. 22.5, Tables 12 and 13; three or more spans, spans
  not differing by more than 15% of the longest, uniform loads):
      end span       mid-span +(DL/12 + LL/10) L^2, support next to end
                     -(DL/10 + LL/9) L^2, shear 0.6 (DL + LL) L
      interior span  mid-span +(DL/16 + LL/12) L^2, support
                     -(DL/12 + LL/9) L^2, shear (0.55 DL + 0.6 LL) L
  with DL and LL the factored loads per metre and L the effective span.
  Shear is taken at the support face, a little conservative compared with
  the critical section at d from the face (Cl. 22.6.2.1).
- Twisting, if the caller gives an even twisting moment t (kN.m per metre):
  Tu = 1.5 t L/2 at each support, or 1.5 t L for a cantilever (torsion.py).

- Point loads (another beam or a column resting on this one), if given:
  statics for simple spans and cantilevers. Tables 12 and 13 do not cover
  them, so a continuous beam is then analysed as five equal spans
  (beam_analysis.py).

- Frame analysis (loads["analysis"], continuous beams): the largest factored
  moments and shear from outside, such as frame.py, instead of the tables:
  sagging, hogging, shear, the same for 1.5 (DL + LL) alone (gravitySagging,
  gravityHogging, gravityShear), reach (m from the support that hogging needs
  top bars) and me (unfactored earthquake end moment, 0 for none).

- Earthquake (continuous beams, IS 13920 frames), if asked for: end moments
  given or estimated, and combined with gravity loads in earthquake.py.

A continuous beam is designed at two sections: mid-span (sagging; T or L
action if flanged) and the support (hogging; slab in tension, so a
rectangle of the web width, with the bottom bars as compression steel).

With IS 13920 ductile detailing, having both sections lets two more checks
run (IS 13920:2016 Cl. 6.2 and 6.3.3):
- Bottom steel at a joint face >= 1/2 the top steel there, and top and
  bottom steel at any section >= 1/4 of the top steel at the joint face.
  Bars are raised to meet these.
- Capacity-design shear: Vu = 1.2 (DL + LL) Lc / 2 + 1.4 (Ms + Mh) / Lc,
  where Ms and Mh are the sagging and hogging moments of resistance of the
  bars provided at the beam ends and Lc the clear span. The hoops and
  stirrups are designed for the larger of this and the gravity shear.
"""

from __future__ import annotations

from typing import Any

import beam_analysis
import earthquake
from constants import SUPPORT_BAR_EXTENSION
from beam_design import _build_verdict_breakdown, _compute_verdict, design_beam
from schema import standardize_result

CONCRETE_UNIT_WEIGHT = 25.0  # kN/m3, IS 875 (Part 1)
LOAD_FACTOR = 1.5
SEISMIC_GRAVITY_FACTOR = 1.2
CAPACITY_FACTOR = 1.4
GRAVITY_ONLY = "All checks satisfied for the gravity loads entered. Earthquake moments are not included."
WITH_EARTHQUAKE = {
    "given": "All checks satisfied for the gravity loads and the earthquake moment entered.",
    "frame": "All checks satisfied for the moments of the frame analysis, earthquake included.",
    "estimate": "All checks satisfied for gravity loads and an estimated earthquake moment. Confirm it with a frame analysis.",
}

# (DL, LL) coefficients, IS 456 Tables 12 and 13
_CONT = {
    "end": {"mid": (1 / 12, 1 / 10), "sup": (1 / 10, 1 / 9), "shear": (0.6, 0.6),
            "midLabel": "near middle of end span", "supLabel": "at support next to end support"},
    "interior": {"mid": (1 / 16, 1 / 12), "sup": (1 / 12, 1 / 9), "shear": (0.55, 0.6),
                 "midLabel": "middle of interior span", "supLabel": "at interior support"},
}


def self_weight(inputs: dict[str, Any]) -> float:
    """kN/m of the beam below the slab (the slab's weight is in its own load)."""
    depth = inputs["D"]
    if (inputs.get("sectionType") or "rectangular") in ("T", "L") and inputs.get("Df"):
        depth -= inputs["Df"]
    return CONCRETE_UNIT_WEIGHT * inputs["b"] / 1000 * depth / 1000


def design_forces(inputs: dict[str, Any]) -> dict[str, Any]:
    loads = inputs["loads"]
    span = inputs["span"]
    support = inputs.get("supportType") or "simply_supported"
    sw = self_weight(inputs) if loads.get("selfWeight", True) else 0.0
    gk = (loads.get("dead") or 0.0) + sw
    qk = loads.get("live") or 0.0
    wd, wl = LOAD_FACTOR * gk, LOAD_FACTOR * qk
    w = wd + wl
    out: dict[str, Any] = {
        "deadLoad": loads.get("dead") or 0.0, "liveLoad": qk, "selfWeight": sw,
        "gk": gk, "qk": qk, "loadFactor": LOAD_FACTOR, "wu": w, "span": span, "supportType": support,
    }
    # Twisting moment spread evenly along the beam (e.g. from a balcony),
    # with the beam held against twist at its supports.
    twist = loads.get("torsion") or 0.0
    if twist:
        out["torsionLoad"] = twist
        out["tu"] = LOAD_FACTOR * twist * span * (1 if support == "cantilever" else 0.5)
    points = loads.get("points") or []
    if points:
        out["points"] = [{"dead": p.get("dead") or 0.0, "live": p.get("live") or 0.0, "at": p["at"],
                          "pu": LOAD_FACTOR * ((p.get("dead") or 0.0) + (p.get("live") or 0.0))} for p in points]
    if loads.get("analysis") and support == "continuous":
        a = loads["analysis"]
        out.update(spanPosition=loads.get("spanPosition") or "end", muSagging=a["sagging"], muHogging=a["hogging"], vu=a["shear"], analysis=a,
                   midLabel="largest in the span", supLabel="at the face of the column", method="Frame analysis")
        if a.get("reach"):
            out["hogReach"] = a["reach"]
        if a.get("me"):
            out["earthquake"] = {"source": "frame", "me": a["me"], "combinations": [], "gravity": {
                "muSagging": a["gravitySagging"], "muHogging": a["gravityHogging"], "vu": a["gravityShear"]}}
        return out
    if points:
        _point_load_forces(inputs, out, wd, wl, points)
    elif support == "cantilever":
        out.update(muSagging=0.0, muHogging=w * span ** 2 / 2, vu=w * span,
                   method="Cantilever: Mu = wL²/2, Vu = wL")
    elif support == "continuous":
        pos = loads.get("spanPosition") or "end"
        c = _CONT[pos]
        out.update(
            spanPosition=pos,
            muSagging=(c["mid"][0] * wd + c["mid"][1] * wl) * span ** 2,
            muHogging=(c["sup"][0] * wd + c["sup"][1] * wl) * span ** 2,
            vu=(c["shear"][0] * wd + c["shear"][1] * wl) * span,
            coefficients={"midDL": c["mid"][0], "midLL": c["mid"][1], "supDL": c["sup"][0],
                          "supLL": c["sup"][1], "shearDL": c["shear"][0], "shearLL": c["shear"][1]},
            midLabel=c["midLabel"], supLabel=c["supLabel"],
            method="IS 456 Cl. 22.5, Tables 12 and 13",
        )
    else:
        out.update(muSagging=w * span ** 2 / 8, muHogging=0.0, vu=w * span / 2,
                   method="Simply supported: Mu = wL²/8, Vu = wL/2")
    if loads.get("earthquake") and support == "continuous":
        _add_earthquake(inputs, out, points)
    return out


def _hanger_moment(inputs):
    """Hogging the two continuous top bars (hangers, at least 2-12) can take."""
    return 0.87 * inputs["fy"] * 226 * 0.9 * 0.9 * inputs["D"] / 1e6


def _add_earthquake(inputs, out, points):
    gk, qk, span = out["gk"], out["qk"], out["span"]
    if points:
        # Dead load alone, unfactored; the rest of the envelope is live load.
        dead, _ = beam_analysis.split_points(points, 1.0)
        r = beam_analysis.continuous(gk, 0.0, dead, [], span, out["spanPosition"])
        hog_d, v_d = r["muHogging"], r["vu"]
        hog_l, v_l = max(out["muHogging"] / LOAD_FACTOR - hog_d, 0.0), max(out["vu"] / LOAD_FACTOR - v_d, 0.0)
    else:
        c = _CONT[out["spanPosition"]]
        hog_d, hog_l = c["sup"][0] * gk * span ** 2, c["sup"][1] * qk * span ** 2
        v_d, v_l = c["shear"][0] * gk * span, c["shear"][1] * qk * span
    eq = earthquake.end_moment(inputs["loads"]["earthquake"], span)
    earthquake.combine(out, eq, hog_d, hog_l, v_d, v_l, points, _hanger_moment(inputs))


def _point_load_forces(inputs, out, wd, wl, points):
    """Design forces with point loads as well as the even load."""
    support, span = out["supportType"], out["span"]
    dead, live = beam_analysis.split_points(points, LOAD_FACTOR)
    everything = [(p["pu"], p["at"]) for p in out["points"]]
    if support == "cantilever":
        r = beam_analysis.cantilever(wd + wl, everything, span)
        out.update(muSagging=0.0, muHogging=r["mu"], vu=r["vu"],
                   method="Cantilever: Mu = wL²/2 + sum(P a), Vu = wL + sum(P)")
    elif support == "continuous":
        pos = inputs["loads"].get("spanPosition") or "end"
        r = beam_analysis.continuous(wd, wl, dead, live, span, pos, _hanger_moment(inputs))
        c = _CONT[pos]
        out.update(spanPosition=pos, muSagging=r["muSagging"], muHogging=r["muHogging"], vu=r["vu"],
                   hogReach=r["hogReach"], midLabel="largest in the span",
                   supLabel="at support next to end support" if pos == "end" else "at an inner support",
                   method="Elastic analysis of five equal spans, live load placed for the worst effect (IS 456 Cl. 22.4.1)")
    else:
        r = beam_analysis.simply_supported(wd + wl, everything, span)
        out.update(muSagging=r["mu"], muHogging=0.0, vu=r["vu"], ra=r["ra"], rb=r["rb"], xMax=r["x"],
                   method="Simply supported, statics")


def support_bar_extension(inputs: dict[str, Any], forces: dict[str, Any] | None, dia: float = 0) -> float:
    """mm that the top bars at a support run past its face: 0.3 x clear span,
    or with point loads as far as the hogging reaches plus max(D, 300). On a
    beam too short for bars of this diameter to grip in that, they run right
    through to the other support."""
    from database import get_development_length

    span, ws = inputs["span"] * 1000, inputs.get("supportWidth") or 230
    ext = SUPPORT_BAR_EXTENSION * (span - ws)
    reach = (forces or {}).get("hogReach")
    if reach:
        ext = max(ext, reach * 1000 - ws / 2 + max(inputs["D"], 300))
    ext = min(ext, (span - ws) / 2)
    return span - ws if dia and ext < get_development_length(inputs["fck"], inputs["fy"], dia) else ext


def _area(sel: dict[str, Any] | None) -> float:
    return sel["totalArea"] if sel and sel.get("fits") else 0.0


def _top_continuous(result: dict[str, Any]) -> float:
    """Top steel running the full length in a mid-span design."""
    return _area(result.get("compressionBars")) or _area(result.get("topBars"))


def _support_inputs(inputs: dict[str, Any]) -> dict[str, Any]:
    sup = {k: v for k, v in inputs.items() if k not in ("loads", "sectionType", "Df", "bf")}
    return sup


def design_beam_from_loads(inputs: dict[str, Any]) -> dict[str, Any]:
    """Design forces from loads, then design the mid-span and (if hogging)
    the support section. Returns the main result (mid-span, or the support
    for a cantilever) with result["loads"] and result["supportSection"]."""
    forces = design_forces(inputs)
    support = forces["supportType"]
    vu = forces["vu"]
    base = {k: v for k, v in inputs.items() if k not in ("loads", "mu", "vu")}
    if forces.get("tu"):
        base.update(tu=forces["tu"], _fullReverseTorsion=True)
    if support == "continuous":
        base["spanPosition"] = forces.get("spanPosition") or "end"

    if support == "cantilever":
        # Hogging at the support: the engine's flanged logic already treats a
        # cantilever as a rectangle of the web width.
        result = design_beam({**base, "mu": forces["muHogging"], "vu": vu})
        forces["designShear"] = vu
        result["loads"] = forces
        if inputs.get("ductile"):
            _seismic_forces_note(result["checks"])
            if result["verdict"] == "SAFE":
                result["verdictReason"] = GRAVITY_ONLY
        result["designSection"] = "support (hogging)"
        return result

    # Cracks are checked under everyday loads, so without the earthquake.
    gravity = (forces.get("earthquake") or {}).get("gravity") or forces
    share = {k: gravity[k] / forces[k] if forces[k] else 1.0 for k in ("muSagging", "muHogging")}

    def run_mid(extra=None, v=vu):
        return design_beam({**base, "_everydayShare": share["muSagging"], "mu": forces["muSagging"], "vu": v, **(extra or {})})

    def run_sup(extra=None, v=vu):
        return design_beam({**_support_inputs(base), "_everydayShare": share["muHogging"], "mu": forces["muHogging"], "vu": v, **(extra or {})})

    mid = run_mid()
    sup = run_sup() if forces["muHogging"] > 0 else None
    ductile = bool(inputs.get("ductile"))
    mid_floors: dict[str, float] = {}
    sup_floors: dict[str, float] = {}

    if ductile and sup is not None:
        # Joint-face rules: re-design with the bar floors twice so the
        # floors settle on the bars actually chosen.
        for _ in range(2):
            top_face = _area(sup.get("tensionBars"))
            mid_floors = {"minTopSteel": top_face / 4}
            mid = run_mid(mid_floors)
            mid_floors["minBottomSteel"] = top_face / 2
            mid = run_mid(mid_floors)
            # At the support the bottom bars (compression there) are the
            # mid-span bottom bars carried through.
            sup_floors = {"minTopSteel": _area(mid.get("tensionBars"))}
            sup = run_sup(sup_floors)

    # Where the support section needs its bottom bars in compression, the
    # mid-span bars that run through have to supply that area.
    if sup is not None:
        need = _area(sup.get("compressionBars"))
        if need > _area(mid.get("tensionBars")):
            mid_floors["minBottomSteel"] = max(mid_floors.get("minBottomSteel") or 0, need)
            mid = run_mid(mid_floors)

    if ductile and sup is not None:
        cap = _capacity_shear(inputs, forces, mid, sup)
        forces["capacityShear"] = cap
        if cap and cap["vu"] > vu:
            mid = run_mid(mid_floors, cap["vu"])
            if sup is not None:
                sup = run_sup(sup_floors, cap["vu"])
            forces["designShear"] = cap["vu"]
        else:
            forces["designShear"] = vu
    else:
        forces["designShear"] = vu

    # One stirrup spacing runs along the beam, so mid-span may not be wider
    # than the support section needs (its tension steel, and so its shear
    # strength, differs, and it has compression bars to hold).
    s_mid = (mid.get("shear") or {}).get("spacingAdopted")
    s_sup = ((sup or {}).get("shear") or {}).get("spacingAdopted")
    if s_mid and s_sup and s_sup < s_mid:
        mid = run_mid({**mid_floors, "_maxStirrupSpacing": s_sup}, forces["designShear"])

    result = mid
    result["loads"] = forces
    result["designSection"] = "mid-span (sagging)"
    if sup is not None:
        _support_anchorage(inputs, sup, forces)
        result["supportSection"] = _summarise_support(sup, forces)
    if ductile:
        _ductile_multi_section_checks(inputs, result, mid, sup, forces)
    _combine_verdict(result)
    return result


def _capacity_shear(inputs, forces, mid, sup):
    """IS 13920:2016 Cl. 6.3.3 with the same bars at both ends."""
    ws = inputs.get("supportWidth") or 230
    lc = inputs["span"] - ws / 1000
    if lc <= 0:
        return None
    ms = (mid.get("providedSection") or {}).get("muR") or 0.0
    mh = (sup.get("providedSection") or {}).get("muR") if sup else 0.0
    mh = mh or 0.0
    gravity = SEISMIC_GRAVITY_FACTOR * (forces["gk"] + forces["qk"]) * lc / 2
    if forces.get("points"):
        # End reaction of the span, on the clear span the even load above uses.
        service = [(p["dead"] + p["live"], p["at"]) for p in forces["points"]]
        gravity += SEISMIC_GRAVITY_FACTOR * beam_analysis.free_shear(0.0, service, inputs["span"])
    sway = CAPACITY_FACTOR * (ms + mh) / lc
    return {"clearSpan": lc, "gravityShear": gravity, "swayShear": sway, "msagging": ms,
            "mhogging": mh, "vu": gravity + sway}




def _support_anchorage(inputs, sup, forces):
    """Top (hogging) bars run 0.3 x clear span past each support face; that
    run must give at least Ld (IS 456 Cl. 26.2.1, 26.2.3.4)."""
    from database import get_development_length

    top = sup.get("tensionBars")
    if not (top and top.get("fits")):
        return
    ext = support_bar_extension(inputs, forces, top["diameter"])
    ld = get_development_length(inputs["fck"], inputs["fy"], top["diameter"])
    sup["checks"]["developmentLengthTension"] = {
        "name": "Development Length - Top Bars at Support", "shortName": "Dev Length (Top)",
        "required": ld, "provided": ext, "status": "SAFE" if ext >= ld else "DETAILING REQUIRED",
        "unit": "mm", "comparator": "\u2265",
        "note": f"Top bars extend {ext:.0f} mm beyond the support face; "
                f"Ld = {ld:.0f} mm.",
    }
    sup["verdict"], sup["verdictReason"] = _compute_verdict(sup["checks"])


def _summarise_support(sup, forces):
    return {
        "mu": forces["muHogging"],
        "label": forces.get("supLabel") or "at support",
        "d": sup["d"],
        "muLim": sup["muLim"],
        "isDoubly": sup["isDoubly"],
        "astTotal": sup["astTotal"],
        "asc": sup["asc"],
        "topBars": sup.get("tensionBars"),
        "bottomBars": sup.get("compressionBars") or sup.get("topBars"),
        "providedSection": sup.get("providedSection"),
        "shear": sup.get("shear"),
        "checks": sup["checks"],
        "verdict": sup["verdict"],
        "verdictReason": sup.get("verdictReason"),
        "ductile": sup.get("ductile"),
        "torsion": sup.get("torsion"),
    }


def _seismic_forces_note(checks):
    checks["ductileSeismicForces"] = {
        "name": "Bending moments from the earthquake itself (IS 1893, load combinations)",
        "shortName": "Earthquake moments", "required": None, "provided": None, "status": "NOT EVALUATED",
        "note": ("Only gravity loads are counted here. A frame that resists earthquakes also bends as the building "
                 "sways. Choose Continuous support and add the earthquake moments before relying on this beam."),
    }


def _seismic_forces_check(checks, mid, sup, forces):
    eq = forces["earthquake"]
    mu_r = (sup.get("providedSection") or {}).get("muR") if sup else None
    need = (sup.get("torsion") or {}).get("me1") or forces["muHogging"]
    checks["ductileSeismicForces"] = {
        "name": "Support bending strength with the earthquake (IS 1893 combinations)", "shortName": "Earthquake moments",
        "required": need, "provided": mu_r, "status": "SAFE" if mu_r and mu_r >= need * (1 - 1e-9) else "UNSAFE",
        "unit": "kN·m", "comparator": "≥",
        "note": (f"The earthquake bends each beam end by ±{eq['me']:.1f} kN·m before load factors ("
                 + ("estimated by the portal method" if eq["source"] == "estimate" else "from the frame analysis") + ")."),
    }


def _ductile_multi_section_checks(inputs, result, mid, sup, forces):
    checks = result["checks"]
    if forces.get("earthquake"):
        _seismic_forces_check(checks, mid, sup, forces)
    else:
        _seismic_forces_note(checks)
    if sup is not None:
        top_face = _area(sup.get("tensionBars"))
        bottom = _area(mid.get("tensionBars"))
        top_cont = _top_continuous(mid)
        need_bottom = top_face / 2
        need_any = top_face / 4
        ok = bottom >= need_bottom * (1 - 1e-9) and min(bottom, top_cont) >= need_any * (1 - 1e-9)
        checks["ductileJointFaceSteel"] = {
            "name": "Bottom steel at joint face ≥ ½ top steel there; any section ≥ ¼ of joint-face top "
                    "steel (IS 13920 Cl. 6.2)",
            "shortName": "Joint-face steel", "required": need_bottom, "provided": bottom,
            "status": "SAFE" if ok else "UNSAFE", "unit": "mm²", "comparator": "≥",
            "note": (f"Top steel at the support face {top_face:.0f} mm². Bottom bars {bottom:.0f} mm² "
                     f"(need ≥ {need_bottom:.0f}); continuous top bars {top_cont:.0f} mm² "
                     f"(need ≥ {need_any:.0f})."),
        }
    else:
        note = ("Simply supported: no support section to check. A beam in an earthquake-resisting "
                "frame is restrained at its ends; design it as continuous to run this check.")
        checks["ductileJointFaceSteel"]["note"] = note
        checks["ductileCapacityShear"]["note"] = note
    cap = forces.get("capacityShear")
    if cap:
        used = forces["designShear"]
        shear_ok = all(checks.get(k, {}).get("status") in (None, "SAFE")
                       for k in ("shearSectionAdequacy", "shearReinforcementSpacing"))
        checks["ductileCapacityShear"] = {
            "name": "Capacity-design shear 1.2(DL+LL) Lc/2 + 1.4(Ms + Mh)/Lc (IS 13920 Cl. 6.3.3)",
            "shortName": "Capacity shear", "required": cap["vu"], "provided": used,
            "status": "SAFE" if used >= cap["vu"] * (1 - 1e-9) and shear_ok else "UNSAFE",
            "unit": "kN", "comparator": "≥",
            "note": (f"Ms = {cap['msagging']:.1f}, Mh = {cap['mhogging']:.1f} kN·m, Lc = "
                     f"{cap['clearSpan']:.2f} m. Stirrups and hoops designed for {used:.1f} kN."),
        }


def _combine_verdict(result):
    """Overall verdict = the worse of the mid-span and support sections."""
    rank = {"SAFE": 0, "NOT EVALUATED": 0, "DETAILING REQUIRED": 1, "UNSAFE": 2}
    verdict, reason = _compute_verdict(result["checks"])
    breakdown = _build_verdict_breakdown(result["checks"])
    sup = result.get("supportSection")
    if sup:
        sv, sr = sup["verdict"], sup.get("verdictReason") or sup["verdict"]
        breakdown.append({"label": "Support section (hogging)", "status": sv})
        if rank[sv] > rank[verdict]:
            verdict, reason = sv, f"Support section: {sr}"
        elif rank[sv] == rank[verdict] and sv != "SAFE":
            reason = f"{reason} Support section: {sr}"
    if verdict == "SAFE" and "ductileSeismicForces" in result["checks"]:
        eq = (result.get("loads") or {}).get("earthquake")
        reason = WITH_EARTHQUAKE[eq["source"]] if eq else GRAVITY_ONLY
    result["verdict"], result["verdictReason"] = verdict, reason
    result["verdictBreakdown"] = breakdown
    result.pop("summary", None)
    standardize_result(result, "beam")
