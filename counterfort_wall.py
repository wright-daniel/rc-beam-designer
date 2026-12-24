"""
counterfort_wall.py

A counterfort retaining wall: a thin upright slab and a base slab tied together
by ribs (counterforts) buried in the earth behind. IS 456:2000, with the
loads, soil and safety factors of retaining_wall.py.

Standing up (tipping, sliding, soil) is worked out per metre as for the
cantilever wall. Strength:
- The upright slab spans sideways between the ribs, w L^2 / 10 at the ribs and
  in the middle, w being the pressure at its foot. Its foot is also held by the
  base: upright bars for 0.05 w L^2.
- The heel spans between the ribs the same way, for the net load at its end.
- The toe is a cantilever, as in retaining_wall.py.
- A rib is a cantilever that grows downwards. It carries the push of one whole
  spacing; the bars follow its sloping back. Shear is reduced by M tan(a) / d
  (Cl. 40.1.1), and level and upright ties hold the two slabs to it.
Sizes are chosen by the app for the lowest cost.
"""

from __future__ import annotations

import math
from typing import Any

import retaining_wall as rw
from code_limits import _check
from column_design_rc import breakdown, verdict
from database import get_development_length, interpolate_tau_c
from slab_panel import bar_area, min_steel_percent, steel_for

SPANS = (2500, 3000, 3500)
RIBS = (250, 300, 350, 400, 450, 500)
MAIN, TIES = (16, 20, 25, 28, 32), (8, 10, 12, 16)
STEP = 50
TAU_MAX = {20: 2.8, 25: 3.1, 30: 3.5, 35: 3.7, 40: 4.0}  # IS 456 Table 20


def _slab(i, w: float, L: float, rib: float, thick: float) -> dict[str, Any]:
    """Bars of a slab over ribs L m apart under w kN/m2."""
    return rw._element(i, rw.FACTOR * w * L * L / 10, rw.FACTOR * w * (L - rib) / 2, thick)


def _press(i, g) -> float:
    """Highest sideways pressure on the upright slab, kN/m2."""
    a, b = g["hs"] - 0.05, g["hs"] + 0.05
    worst = 0.0
    for c in rw._cases(i):
        p = (rw._push(i, c, b, g["dry"])[0] - rw._push(i, c, a, g["dry"])[0]) / 0.1
        if i.get("strip"):  # its pressure is highest near the top
            p = max(p + 0.0, max(((rw._push(i, c, z + 0.05, g["dry"])[0] + rw._strip(i, c, z + 0.05)[0]) - (rw._push(i, c, z - 0.05, g["dry"])[0] + rw._strip(i, c, z - 0.05)[0])) / 0.1
                                 for z in (g["hs"] * k / 12 for k in range(1, 13))))
        worst = max(worst, p + c["kh"] * rw.CONCRETE_UNIT * g["stem"])
    return worst


def _ties(i, pull: float, rib: float) -> dict[str, Any]:
    """Two-legged ties across a rib for `pull` kN on each metre."""
    need = pull * 1000 / (0.87 * min(i["fy"], 415))  # mm2 per metre
    least = 0.4 * rib * 1000 / (0.87 * min(i["fy"], 415))  # Cl. 26.5.1.6
    for dia in TIES:
        sp = int(min(2 * bar_area(dia) * 1000 / max(need, least), 300) // 10 * 10)
        if sp >= 100:
            break
    return {"dia": dia, "spacing": max(sp, 10), "astRequired": max(need, least), "astProvided": 2 * bar_area(dia) * 1000 / max(sp, 10), "ok": sp >= 100, "notation": f"{dia} mm 2-legged at {max(sp, 10)} mm"}


def _rib(i, g, rows, L: float, rib: int) -> dict[str, Any]:
    """The rib at its foot, for one spacing of wall."""
    cases = rw._cases(i)
    M, V = (rw.FACTOR * L * max(x) for x in zip(*(rw._stem_forces(i, g, c, g["hs"]) for c in cases)))
    lean = g["heel"] / g["hs"]
    D = (g["stem"] + g["heel"]) * 1000
    best = None
    for dia in MAIN:
        across = int((rib - 2 * i["cover"] + max(dia, 25)) // (dia + max(dia, 25)))
        if across < 2:
            continue
        for layers in (1, 2, 3):
            back = i["cover"] + 10 + dia * layers / 2 + 25 * (layers - 1) / 2
            flat = D - back  # level depth to the bars
            d = flat * math.cos(math.atan(lean))
            per_m = steel_for(M * 1000 / rib, d, i["fck"], i["fy"])
            if per_m is None:
                continue
            area = max(per_m * rib / 1000, 0.85 * rib * d / i["fy"])
            n = max(math.ceil(area / bar_area(dia) - 1e-9), 2)
            if n > across * layers:
                continue
            if best is None or n * bar_area(dia) < best["n"] * bar_area(best["dia"]):
                best = {"dia": dia, "n": n, "layers": math.ceil(n / across), "d": d, "flat": flat, "astRequired": area, "astProvided": n * bar_area(dia), "notation": f"{n} bars of {dia} mm"}
            break
    if best is None:
        return {"ok": False, "mu": M, "vu": V}
    net = max(V - M * 1000 * lean / best["d"], 0.0)
    tau = net * 1000 / (rib * best["flat"])
    tau_c = interpolate_tau_c(i["fck"], 100 * best["astProvided"] / (rib * best["d"]))
    hold = max(tau - tau_c, 0.0) * rib  # N per mm of height, for the ties
    out = {**best, "ok": tau <= TAU_MAX[i["fck"]], "mu": M, "vu": V, "net": net, "tauV": tau, "tauC": tau_c, "shearTies": hold}
    return out


def _build(i, s, stem_bars=None) -> dict[str, Any]:
    g = rw._shape(i, {**s, "top": s["stem"], "rib": s["rib"] / s["span"]})
    rows = [rw._stability(i, g, c) for c in rw._cases(i)]
    L, rib = s["span"] / 1000, s["rib"] / 1000
    press = _press(i, g)
    thick = g["base"] * 1000
    f = rw._base_forces(i, g, rows)
    hang = _heel_load(i, g, rows)
    r = {"kind": "counterfort", **s, "heel": round(g["heel"] * 1000), "geometry": g, "rows": rows, "press": press, "hang": hang,
         "stemBars": stem_bars or _slab(i, press, L, rib, g["stem"] * 1000), "upright": rw._element(i, rw.FACTOR * 0.05 * press * L * L, 0.0, g["stem"] * 1000), "heelBars": _slab(i, hang, L, rib, thick),
         "toeBars": rw._element(i, f["toeM"], f["toeV"], thick), "ribBars": _rib(i, g, rows, L, s["rib"]),
         "baseAlong": rw._spread(i, thick, min_steel_percent(i["fy"]))}
    r["levelTies"] = _ties(i, rw.FACTOR * press * (L - rib) + r["ribBars"].get("shearTies", 0.0), s["rib"])
    r["uprightTies"] = _ties(i, rw.FACTOR * hang * (L - rib), s["rib"])
    r["steel"] = _steel(i, g, r)
    r["concrete"] = g["stem"] * g["hs"] + g["base"] * g["B"] + g["key"] * g["stem"] + rib / L * g["heel"] * g["hs"] / 2
    r["dig"] = g["B"] * i["depth"] + g["key"] * g["stem"]
    r["cost"] = _cost(i, g, s, r["steel"])
    return r


def _heel_load(i, g, rows) -> float:
    """Highest net load down on the end of the heel, kN/m2."""
    wet = min(max(g["H"] - g["dry"] - g["base"], 0.0), g["hs"])
    earth = i["gamma"] * (g["hs"] - wet) + (i["gamma"] + 2.0) * wet + i["gamma"] * rw._rise(i, g)
    q = (i.get("surcharge") or 0.0) + (i.get("strip") or 0.0 if (i.get("stripFrom") or 0.0) < g["heel"] else 0.0)
    hw = g["H"] - g["dry"]
    return max(max((earth + rw.CONCRETE_UNIT * g["base"]) * (1 - r["kv"]) + (2 * r["drag"] / g["heel"] if g["heel"] else 0.0) + (q if s["load"] else 0.0) - s["qHeel"] - rw.WATER_UNIT * hw, 0.0)
               for r in rows for s in r["soil"])


def _steel(i, g, r) -> float:
    kg = lambda b, length, run=1.0: run * 1000 / b["spacing"] * length * b["dia"] ** 2 / 162.2  # noqa: E731
    L, rb = r["span"] / 1000, r["ribBars"]
    out = 2 * kg(r["stemBars"], 1.0, g["hs"]) + 2 * kg(r["upright"], g["hs"] + g["base"]) + 2 * kg(r["heelBars"], 1.0, g["heel"]) + kg(r["toeBars"], g["B"]) + kg(r["baseAlong"], g["B"]) + kg(r["baseAlong"], 1.0, g["toe"] + g["stem"])
    if rb.get("n"):
        out += rb["n"] * (math.hypot(g["hs"], g["heel"]) + g["base"] + 1.0) * rb["dia"] ** 2 / 162.2 / L * 0.8  # a fifth of it stops higher up
    out += kg(r["levelTies"], g["heel"] + 2 * g["stem"] + 0.4, g["hs"]) / L + kg(r["uprightTies"], g["hs"] + 2 * g["base"], g["heel"]) / L
    if g["key"]:
        out += kg(r["upright"], 2 * g["key"] + g["stem"])
    return out


def _cost(i, g, s, steel: float) -> float:
    rib = s["rib"] / s["span"]
    volume = g["stem"] * g["hs"] + g["base"] * g["B"] + g["key"] * g["stem"] + rib * g["heel"] * g["hs"] / 2
    forms = 2 * (g["hs"] + g["base"]) + g["heel"] * g["hs"] * 1000 / s["span"]
    return volume * (rw.CONCRETE_COST + 100 * (i["fck"] - 25)) + steel * rw.STEEL_COST + forms * rw.FORM_COST + (g["B"] * i["depth"] + g["key"] * g["stem"]) * rw.DIG_COST + \
        (rw.GRAVEL * g["hs"] * rw.DRAIN_COST if i.get("drain") == "yes" else 0.0)


def _grips(i, r):
    ld = lambda b: get_development_length(i["fck"], i["fy"], b["dia"]) * min(max(b["astRequired"] / b["astProvided"], 0.3), 1.0)  # noqa: E731
    out = [("Toe", "bottom bars in the toe", ld(r["toeBars"]), r["toe"] - i["cover"] + 8 * r["toeBars"]["dia"], "Make the toe longer.")]
    if r["ribBars"].get("n"):
        out.append(("Rib", "rib bars in the base", ld(r["ribBars"]), r["base"] - i["cover"] - 20 + r["heel"] - i["cover"], "Make the heel longer."))
    return out


def _passes(i, r) -> bool:
    return rw._stands(i, r["rows"]) and all(r[k]["ok"] for k in ("stemBars", "upright", "heelBars", "toeBars", "ribBars", "levelTies", "uprightTies")) and all(h >= n for *_, n, h, _ in _grips(i, r)) and \
        _key(i, r)[0] <= _key(i, r)[1]


def _key(i, r) -> tuple[float, float]:
    if not r["key"]:
        return 0.0, 0.0
    return rw.FACTOR * r["rows"][0]["passive"] * r["key"] / 1000 * 0.6, r["upright"]["muR"]


def _choose(i) -> dict[str, Any] | None:
    H, best = i["height"] + i["depth"], None
    cases = rw._cases(i)
    bases = range(300, min(rw.MAX_BASE, int(i["depth"] * 1000)) + 1, 100)
    for span in SPANS:
        L = span / 1000
        for base in bases:
            g = rw._shape(i, {"stem": 250, "top": 250, "base": base, "B": 2000, "toe": 500, "key": 0})
            stem = next((t for t in range(200, 501, STEP) if _slab(i, _press(i, {**g, "stem": t / 1000}), L, 0.3, t)["ok"]), None)
            if stem is None:
                continue
            for toe in range(300, int(H * 300) + 100, 200):
                for key in (0, 400, 600):
                    B = rw._width(i, cases, stem, base, toe, key, best["cost"] if best else None)
                    if B == rw.TOO_HARD:
                        break
                    if B is None:
                        continue
                    done = False
                    for wide in (B, B + 200):
                        for rib in RIBS:
                            size = {"stem": stem, "base": base, "B": wide, "toe": toe, "key": key, "span": span, "rib": rib}
                            r = _build(i, size)
                            if _passes(i, r):
                                if best is None or r["cost"] < best["cost"]:
                                    best = r
                                done = True
                                break
                            if not (r["heelBars"]["ok"] and r["toeBars"]["ok"] and r["stemBars"]["ok"]):
                                break  # a thicker rib does not help those
                        if done:
                            break
                    if key == 0 and B <= stem + toe + 0.5 * H * 1000:
                        break
    return best


def design_counterfort(inputs: dict[str, Any]) -> dict[str, Any]:
    i = {"water": 0.0, "surcharge": 0.0, **inputs}
    r = _choose(i)
    if r is None:  # nothing passes: show a well-proportioned one
        H = (i["height"] + i["depth"]) * 1000
        up = lambda x: int(math.ceil(x / STEP) * STEP)  # noqa: E731
        base = min(max(300, up(H / 14)), int(i["depth"] * 1000 / STEP) * STEP)
        r = _build(i, {"stem": max(200, up(H / 28)), "base": base, "B": up(0.7 * H), "toe": up(0.17 * H), "key": 0, "span": 3000, "rib": 300})
    r.update(ka=rw._ka(i["phi"], i.get("slope") or 0.0), kp=1 / rw._ka(i["phi"]), kae=max((c["k"] for c in rw._cases(i) if c["eq"]), default=None), weights=rw._weights(i, r["geometry"]),
             earthquake=bool(i.get("zone")), water=rw.standing_water(i))
    if r["rows"][0]["drag"]:
        r["weights"].append({"name": "Pull of the sloping earth", "w": r["rows"][0]["drag"], "x": r["geometry"]["B"], "y": 0.0})
    r["blocked"] = rw.blocked(i, r["geometry"], rw._stability, rw._stands)
    r["checks"] = _checks(i, r)
    r["verdictBreakdown"] = breakdown(r["checks"], [("Tipping over", "overturning"), ("Sliding", "sliding"), ("Soil", ("soil", "uplift")), ("Bending", "bending"), ("Shear", "shear"),
                                                    ("Bars", ("ties", "spacing", "anchorage")), ("Durability", ("nominalCover", "concreteGrade"))])
    r["verdict"], r["verdictReason"] = verdict(r["verdictBreakdown"], "wall")
    if r["verdict"] == "SAFE" and not r["earthquake"]:
        r["verdictReason"] = "All checks satisfied for the loads entered. Earthquake forces are not included."
    return r


def _checks(i, r) -> dict[str, dict[str, Any]]:
    c = rw.standing_checks(i, r, "Make the base wider.")
    for key, name, bars in (("Stem", "upright slab", "stemBars"), ("Foot", "upright slab at its foot", "upright"), ("Heel", "heel", "heelBars"), ("Toe", "toe", "toeBars")):
        b = r[bars]
        c[f"bending{key}"] = _check(f"Bending strength of the {name} (Annex G-1.1)", f"Bending, {name}", b["mu"], b["muR"], not b["tooThin"] and b["muR"] >= b["mu"] * (1 - 1e-9), "kN\u00b7m/m", "\u2265", b["notation"])
        if b["vu"]:
            c[f"shear{key}"] = _check(f"Shear in the {name} (Cl. 40.2)", f"Shear, {name}", b["tauC"], b["tauV"], b["tauV"] <= b["tauC"], "N/mm\u00b2", "\u2264")
    rb = r["ribBars"]
    c["bendingRib"] = _check("Steel in the ribs (Annex G-1.1)", "Bending, rib", rb.get("astRequired", 0.0), rb.get("astProvided", 0.0), bool(rb.get("n")), "mm\u00b2", "\u2265", rb.get("notation"), "The bars do not fit. Make the ribs thicker or the heel longer.")
    if rb.get("n"):
        c["shearRib"] = _check("Highest shear stress in the ribs (Table 20)", "Shear, rib", TAU_MAX[i["fck"]], rb["tauV"], rb["tauV"] <= TAU_MAX[i["fck"]], "N/mm\u00b2", "\u2264")
    for key, name in (("levelTies", "level ties, wall to rib"), ("uprightTies", "upright ties, heel to rib")):
        t = r[key]
        c[f"ties{key}"] = _check(f"Steel in the {name} (Cl. 40.4)", name[0].upper() + name[1:], t["astRequired"], t["astProvided"], t["ok"], "mm\u00b2/m", "\u2265", t["notation"])
    if r["key"]:
        need, have = _key(i, r)
        c["bendingKey"] = _check("Bending strength of the key (Annex G-1.1)", "Bending, key", need, have, have >= need, "kN\u00b7m/m", "\u2265")
    for key, name, need, have, text in _grips(i, r):
        c[f"anchorage{key}"] = _check(f"Grip of the {name} (Cl. 26.2.1)", f"Grip, {key.lower()}", need, have, have >= need, "mm", "\u2265", None, text)
    rw.cover_checks(i, c)
    return c
