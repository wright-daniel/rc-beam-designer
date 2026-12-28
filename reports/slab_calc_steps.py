"""
reports/slab_calc_steps.py

Step-by-step calculation for a design_slab_panel() result, in the same shape
as reports/beam_calc_steps.py, with the plain-language reason for each step
that Learn mode shows. Values are read from the engine result.
"""

from __future__ import annotations

from typing import Any

from database import get_xu_max_ratio
from reports.beam_calc_steps import _frac, _n, _step, crack_steps
from reports.beam_learn import explain
from slab_panel import EFFECTIVE_WIDTH, min_steel_percent


def _why(step: dict[str, Any], why: str) -> dict[str, Any]:
    step["why"] = why
    return step


def _section(title: str, intro: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
    return {"title": title, "intro": intro, "steps": steps}


def build_slab_calc_steps(i: dict[str, Any], r: dict[str, Any]) -> list[dict[str, Any]]:
    w, c = r["loads"], r["coefficients"]
    fck, fy, D, lx, ly = i["fck"], i["fy"], i["D"], i["lx"], i.get("ly")
    kind = r["kind"]
    strips = {s["key"]: s for s in r["strips"]}
    out = [_section("Loads", "A slab is designed as a strip one metre wide, so every load is per square metre.", [
        _why(_step("Self-weight", "25 kN/m3 x D", f"25 x {_n(D / 1000, 3)}", w["selfWeight"], "kN/m2", "IS 875-1"),
             "The slab has to carry itself first. It is often the biggest load."),
        _why(_step("Dead load", "self-weight + floor finish and partitions", f"{_n(w['selfWeight'], 2)} + {_n(w['floorFinish'], 2)}",
                   w["dead"], "kN/m2"), "Everything permanent, added together."),
        _why(_step("Factored load", "wu = 1.5 (dead + live)", f"1.5 x ({_n(w['dead'], 2)} + {_n(w['live'], 2)})", w["wu"],
                   "kN/m2", "Table 18", key="wu"), "Loads may turn out higher than expected, so they are raised by half for safety."),
    ])]

    phi, phi2 = i["barDia"], i["distBarDia"]
    out.append(_section("Effective depth", "Only the depth down to the middle of the bars does useful work.", [
        _why(_step("Effective depth, short span", "d = D - cover - phi/2", f"{_n(D, 0)} - {_n(i['cover'], 0)} - {phi}/2", r["d"], "mm",
                   "Cl. 23.0", key="d"), "The short-span bars carry the most, so they go in the outer layer."),
        _why(_step("Effective depth, long span", "d - phi/2 - phi2/2", f"{_n(r['d'])} - {phi}/2 - {phi2}/2", r["dLong"], "mm"),
             "The other bars sit on top of the first layer, so they are a little less deep."),
    ]))

    out.append(_section("Bending moments", {
        "cantilever": "A slab held at one edge bends downwards everywhere, so the top face is stretched.",
        "one-way": "The long span is more than twice the short one, so the slab bends almost only across the short span.",
        "two-way": "The slab is close to square, so it carries load both ways. The code tables share the load between them.",
    }[kind], _moment_steps(i, r, w, c, strips)))

    steel = []
    xu = get_xu_max_ratio(fy)
    main = [s for s in r["strips"] if s["role"] == "main"]
    lim = 0.36 * xu * (1 - 0.42 * xu) * fck * EFFECTIVE_WIDTH * r["d"] ** 2 / 1e6
    steel.append(_why(_step("Largest moment this thickness can take", "Mu,lim = 0.36 (xu,max/d) (1 - 0.42 xu,max/d) fck b d^2",
                            f"0.36 x {xu} x (1 - 0.42 x {xu}) x {fck} x 1000 x {_n(r['d'])}^2", lim, "kN.m/m", "Annex G-1.1(c)"),
                      "Above this the concrete would crush before the steel gives warning."))
    steel.append(_why(_step("Minimum steel", f"{min_steel_percent(fy):g}% of b D", f"{min_steel_percent(fy) / 100:g} x 1000 x {_n(D, 0)}",
                            r["astMin"], "mm2/m", "Cl. 26.5.2.1", key="astMin"),
                      "Some steel is always needed to hold cracks from drying and temperature."))
    for s in main:
        steel.append(_why(_step(f"Steel: {s['label'].lower()}", "Ast = 0.5 fck/fy (1 - sqrt(1 - 4.6 Mu / (fck b d^2))) b d",
                                f"Mu = {_n(s['mu'], 2)} kN.m, d = {_n(s['d'])} mm", s["astMoment"], "mm2/m", "Annex G-1.1(b)",
                                "The slab is too thin for this moment." if s["tooThin"] else
                                "Less than the minimum, so the minimum is used." if s["astMoment"] < s["astMin"] else None),
                          "The steel area that balances the bending in this strip."))
        steel.append(_why(_step(f"Bars: {s['label'].lower()}", "Ast provided = 1000 x bar area / spacing",
                                f"{s['notation']} (needs {_n(s['astRequired'], 0)}, spacing at most {_n(s['maxSpacing'], 0)} mm)",
                                s["astProvided"], "mm2/m", "Cl. 26.3.3", s.get("note")),
                          "Closer bars give more steel in each metre."))
        steel.append(_why(_step(f"Strength: {s['label'].lower()}", "Mu,R = 0.87 fy Ast d (1 - Ast fy / (b d fck))",
                                f"0.87 x {fy} x {_n(s['astProvided'], 0)} x {_n(s['d'])} x (1 - {_n(s['astProvided'], 0)} x {fy} / "
                                f"(1000 x {_n(s['d'])} x {fck}))", s["muR"], "kN.m/m", "Annex G-1.1(b)",
                                f"Must be at least {_n(s['mu'], 2)}."),
                          "What the chosen bars can really carry."))
    for s in r["strips"]:
        if s["role"] == "distribution":
            steel.append(_why(_step("Distribution bars", None, f"{s['notation']}", s["astProvided"], "mm2/m", "Cl. 26.5.2.1"),
                              "Bars across the main ones spread uneven loads and control cracks."))
        elif s["role"] == "edge":
            steel.append(_why(_step(s["label"], "half of the span steel, not less than the minimum", s["notation"],
                                    s["astProvided"], "mm2/m", "Annex D-1.6" if kind == "two-way" else "Cl. 22.5.2"),
                              "A wall or beam grips the slab edge a little, so the top face can crack there."))
    cs = r.get("cornerSteel")
    if cs:
        for key, text, share in (("both", "both edges end", "3/4"), ("one", "one edge ends", "3/8")):
            if cs[key]:
                steel.append(_why(_step(f"Corner mesh where {text}", f"{share} of the short-span steel, each way, top and bottom",
                                        f"{cs[key]['notation']}, {_n(cs['size'], 2)} m each way", cs[key]["area"], "mm2/m",
                                        "Annex D-1.8 to D-1.10"), "Corners that are held down try to twist and need a mesh."))
    out.append(_section("Steel", "Now choose bars that are strong enough in each place.", steel))

    sh = r["shear"]
    out.append(_section("Shear", "Slabs have no stirrups, so the concrete alone must carry the shear.", [
        _why(_step("Shear at the support", None, None, r["vu"], "kN/m", (c or {}).get("table") if kind == "one-way" and c else None,
                   key="vu"), "Shear is largest where the load passes into the support."),
        _why(_step("Shear stress", "tau_v = Vu / (b d)", None, sh["tauV"], "N/mm2", "Cl. 40.1", key="tauV"),
             "The shear force spread over the depth."),
        _why(_step("Concrete shear strength", "tau_c, from Table 19", f"for {_n(sh['pt'], 2)}% steel and M{fck}", sh["tauC"], "N/mm2",
                   "Table 19"), "Better concrete and more steel both help."),
        _why(_step("Allowed shear stress", "k tau_c, not over half of tau_c,max", f"{_n(sh['k'], 2)} x {_n(sh['tauC'], 2)}",
                   sh["allowed"], "N/mm2", "Cl. 40.2.1.1"), "Thin slabs are stronger in shear than beams, so the code allows a bonus k."),
    ]))

    df = r["deflection"]
    out.append(_section("Deflection", "A slab that is strong enough can still sag too much. Limiting span to depth keeps it stiff.", [
        _why(_step("Steel stress for deflection", "fs = 0.58 fy (steel needed / steel provided)", None, df["fs"], "N/mm2", "Fig. 4"),
             "Steel that works less hard stretches less, so the slab sags less."),
        _why(_step("Factor for tension steel", "kt = 1 / (0.225 + 0.00322 fs + 0.625 log10 pt), up to 2",
                   f"fs = {_n(df['fs'], 0)}, pt = {_n(df['pt'], 3)}", df["kt"], "", "Fig. 4", key="kt"),
             "Lightly stressed slabs may be more slender."),
        _why(_step("Allowed span / depth", "basic ratio x kt" + (" x 10/span" if df["spanFactor"] != 1 else ""),
                   f"{df['basic']} x {_n(df['kt'], 2)}", df["allowed"], "", "Cl. 23.2.1",
                   "23 is midway between 20 and 26, for a slab that carries on over one long edge only." if df["basic"] == 23 else None,
                   key="allowedLd"), "The code limit for the way the slab is supported."),
        _why(_step("Actual span / depth", "lx / d", f"{_n(lx * 1000, 0)} / {_n(r['d'])}", df["actual"], "", "Cl. 23.2.1",
                   key="actualLd"), "Must not be more than the allowed value."),
    ]))
    if r.get("crack"):
        cr = r["crack"]
        steps = explain([{"title": "Crack width", "steps": crack_steps(cr, mu=strips[cr["strip"]]["mu"])}])[0]
        steps["steps"][0]["note"] = f"For {strips[cr['strip']]['label'].lower()}, where cracks are widest."
        out.append(steps)
    return out


def _moment_steps(i, r, w, c, strips) -> list[dict[str, Any]]:
    lx, ly = i["lx"], i.get("ly")
    wu = _n(w["wu"], 2)
    kind = r["kind"]
    if kind == "cantilever":
        pu = 1.5 * w["edge"]
        if r["case"] != "1.5 (DL + LL)":
            fd, fl = (1.2, 1.2) if "LL" in r["case"] else (1.5, 0.0)
            fd *= 1 + i["shake"]
            return [_why(_step("Moment at the support", f"Mu = ({_n(fd, 2)} dead + {_n(fl, 2)} live) lx^2 / 2 + {_n(fd, 2)} P lx",
                               f"({_n(fd, 2)} x {_n(w['dead'], 2)} + {_n(fl, 2)} x {_n(w['live'], 2)}) x {_n(lx, 2)}^2 / 2 + {_n(fd, 2)} x {_n(w['edge'], 2)} x {_n(lx, 2)}",
                               strips["top"]["mu"], "kN.m/m", "IS 1893-1 Cl. 7.12.2.2", key="mu"),
                         f"An earthquake also shakes what sticks out up and down, here by {_n(i['shake'], 2)} of its weight. That is worse than 1.5 (dead + live).")]
        return [_why(_step("Moment at the support", "Mu = wu lx^2 / 2" + (" + 1.5 P lx" if pu else ""),
                           f"{wu} x {_n(lx, 2)}^2 / 2" + (f" + {_n(pu, 2)} x {_n(lx, 2)}" if pu else ""), strips["top"]["mu"], "kN.m/m",
                           key="mu"), "All the load hangs off the support, so the bending is largest there.")]
    steps = [_why(_step("Span ratio", "ly / lx", f"{_n(ly, 2)} / {_n(lx, 2)}", ly / lx, "", "Cl. 24.4",
                        "Over 2: one-way slab." if kind == "one-way" else "2 or less: two-way slab.", key="ratio"),
                  "Decides whether the slab carries load one way or both ways.")]
    if kind == "one-way":
        if not c:
            return steps + [_why(_step("Span moment", "Mu = wu lx^2 / 8", f"{wu} x {_n(lx, 2)}^2 / 8", strips["shortBottom"]["mu"],
                                       "kN.m/m", key="mu"), "A strip resting on two supports bends most in the middle.")]
        for key, name, k in (("shortBottom", "Span moment", "mid"), ("shortTop", "Support moment", "sup")):
            a, b = c[k]
            steps.append(_why(_step(name, f"Mu = ({_frac(a)} wd + {_frac(b)} wl) lx^2",
                                    f"({_frac(a)} x {_n(w['wd'], 2)} + {_frac(b)} x {_n(w['wl'], 2)}) x {_n(lx, 2)}^2", strips[key]["mu"],
                                    "kN.m/m", "Table 12", f"wd, wl: factored dead and live load; {c['span']}, three or more similar spans."),
                              "Slabs that carry on over supports share load with their neighbours."))
        return steps
    steps.append(_why(_step("Panel type", None, f"{c['table']}: {c['name']}", None, "", c["table"]),
                      "Edges that carry on into the next slab are stiffer and attract more bending."))
    for key, sym, name in (("shortBottom", "axPos", "Short span, middle"), ("shortTop", "axNeg", "Short span, over the edge"),
                           ("longBottom", "ayPos", "Long span, middle"), ("longTop", "ayNeg", "Long span, over the edge")):
        if key in strips:
            steps.append(_why(_step(name, "Mu = alpha wu lx^2", f"{_n(c[sym], 4)} x {wu} x {_n(lx, 2)}^2", strips[key]["mu"], "kN.m/m",
                                    c["table"] + (", Annex D-1" if c["table"] == "Table 26" else ", Annex D-2"), key=key),
                              "The table gives alpha for this panel shape. Both directions use the short span."))
    return steps
