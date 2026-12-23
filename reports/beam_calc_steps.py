"""
reports/beam_calc_steps.py

Turns a design_beam() result into a step-by-step calculation: for each
step the clause, the formula, the numbers substituted and the value. The
PDF calculation sheet renders this, and the web app's Learn mode can render
the same structure.

No new engineering here. Values are read from the engine result; where a
step shows an intermediate that the engine does not store (e.g. Mu,lim
written out), it is the same expression the engine evaluates, and
tests/reports/test_beam_calc_steps.py checks that every displayed value
agrees with the engine.
"""

from __future__ import annotations

import math
from typing import Any

from database import get_tau_c_max, get_xu_max_ratio
from reports.beam_learn import explain


def _n(x: float | None, digits: int = 1) -> str:
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "-"
    return f"{x:,.{digits}f}"


def _step(label, formula=None, substitution=None, value=None, unit="", clause=None, note=None, key=None):
    return {
        "key": key,
        "label": label,
        "formula": formula,
        "substitution": substitution,
        "value": value,
        "unit": unit,
        "clause": clause,
        "note": note,
    }


def build_beam_calc_steps(inputs: dict[str, Any], result: dict[str, Any]) -> list[dict[str, Any]]:
    b, D, c = inputs["b"], inputs["D"], inputs["cover"]
    fck, fy, mu = inputs["fck"], inputs["fy"], inputs["mu"]
    phi = inputs["mainBarDia"]
    phi_st = inputs.get("stirrupDia") or 8
    d = result["d"]
    ratio = get_xu_max_ratio(fy)
    xu_max = result["xuMax"]
    mu_lim = result["muLim"]
    sections: list[dict[str, Any]] = []
    geo = result.get("flange")

    # Loads and design forces (when the beam was designed from its loads) --
    lo = result.get("loads")
    if lo:
        sections.append({"title": "Loads and design forces", "steps": _load_steps(lo, inputs)})

    # Twisting: equivalent forces; from here on Mu means Me1.
    tor = result.get("torsion")
    if tor:
        mu = tor["me1"]
        same = ("The largest Mu, Vu and Tu are used together, on the safe side." if tor["fullReverse"]
                else "Mu, Vu and Tu are taken as acting at the same section.")
        sections.append({"title": "Twisting (torsion)", "steps": [
            _step("Equivalent shear", "Ve = Vu + 1.6 Tu / b",
                  f"{_n(tor['vu'])} + 1.6 x {_n(tor['tu'])}x10^3 / {_n(b,0)}", tor["ve"], "kN", "Cl. 41.3.1", same,
                  key="ve"),
            _step("Moment from twisting", "Mt = Tu (1 + D/b) / 1.7",
                  f"{_n(tor['tu'])} x (1 + {_n(D,0)}/{_n(b,0)}) / 1.7", tor["mt"], "kN.m", "Cl. 41.4.2", key="mt"),
            _step("Equivalent moment, main steel", "Me1 = Mu + Mt", f"{_n(tor['mu'])} + {_n(tor['mt'])}",
                  tor["me1"], "kN.m", "Cl. 41.4.2", "Used as Mu in the steps that follow.", key="me1"),
            _step("Equivalent moment, opposite face", "Me2 = Mt" if tor["fullReverse"] else "Me2 = Mt - Mu, if Mt > Mu",
                  None, tor["me2"], "kN.m", "Cl. 41.4.2.1",
                  "Near a support twisting is largest while the span moment is small, so all of Mt is used."
                  if tor["fullReverse"] else None if tor["me2"] else "Mt is not more than Mu: no extra steel needed.",
                  key="me2"),
        ]})

    # 0. Flanged section ---------------------------------------------------
    if geo:
        fl: list[dict[str, Any]] = []
        if geo.get("bfCode"):
            l0_note = ("l0 = 0.7 x span (continuous)" if (inputs.get("supportType") == "continuous")
                       else "l0 = span (simply supported)")
            k = "6" if geo["type"] == "T" else "12"
            m = "6" if geo["type"] == "T" else "3"
            fl.append(_step("Effective flange width by code", f"bf = {geo['formula']}",
                            f"{_n(geo['l0'],0)}/{k} + {_n(b,0)} + {m} x {_n(geo['Df'],0)}",
                            geo["bfCode"], "mm", "Cl. 23.1.2", l0_note))
        if geo.get("bfActual"):
            fl.append(_step("Flange width available", None, "as given", geo["bfActual"], "mm", "Cl. 23.1.2",
                            "bw plus half the clear distance to the next beam on each flanged side."))
        fl.append(_step("Effective flange width used", None, None, geo["bf"], "mm", "Cl. 23.1.2",
                        f"{'T' if geo['type'] == 'T' else 'L'}-beam, flange thickness Df = {_n(geo['Df'],0)} mm, "
                        f"web width bw = {_n(b,0)} mm.", key="bf"))
        sections.append({"title": f"{geo['type']}-beam flange", "steps": fl})
    elif result.get("flangeNote"):
        sections.append({"title": "Flange", "steps": [
            _step("Section acts as a rectangle", None, None, None, "", "Cl. 23.1.2", result["flangeNote"])]})

    # 1. Section and materials -------------------------------------------
    if geo:
        df_d = geo["Df"] / d
        yf_note = ("Df/d <= 0.2, so yf = Df." if df_d <= 0.2
                   else "Df/d > 0.2, so yf = 0.15 xu,max + 0.65 Df (not more than Df).")
        if xu_max <= geo["Df"]:
            mulim_step = _step("Limiting moment of resistance", "Mu,lim = 0.36 fck bf xu,max (d - 0.42 xu,max)",
                               f"xu,max = {_n(xu_max)} <= Df = {_n(geo['Df'],0)}: rectangle of width bf",
                               mu_lim, "kN.m", "Annex G-2.2", key="muLim")
        else:
            mulim_step = _step("Limiting moment of resistance",
                               "Mu,lim = 0.36 fck bw xu,max (d - 0.42 xu,max) + 0.45 fck (bf - bw) yf (d - yf/2)",
                               f"bf = {_n(geo['bf'],0)}, bw = {_n(b,0)}, Df/d = {_n(df_d,3)}",
                               mu_lim, "kN.m", "Annex G-2.2", yf_note, key="muLim")
    else:
        mulim_step = _step("Limiting moment of resistance", "Mu,lim = 0.36 fck b xu,max (d - 0.42 xu,max)",
                           f"0.36 x {fck} x {_n(b,0)} x {_n(xu_max)} x ({_n(d)} - 0.42 x {_n(xu_max)}) / 10^6",
                           mu_lim, "kN.m", "Annex G-1.1(c)", key="muLim")
    sections.append({
        "title": "Section and materials",
        "steps": [
            _step("Effective depth", "d = D - c - phi_st - phi/2",
                  f"{_n(D,0)} - {_n(c,0)} - {_n(phi_st,0)} - {_n(phi,0)}/2", d, "mm",
                  "Cl. 26.4.1", "Nominal cover is measured to the stirrup.", key="d")
            if not result.get("redesign") else
            _step("Effective depth (redesigned)", "d = centroid of the bars provided", None, d, "mm",
                  "Cl. 26.4.1", result["redesign"]["reason"] + (
                      f" Top steel centroid d' = {_n(result['redesign']['dPrimeDesign'],0)} mm."
                      if result["redesign"].get("dPrimeDesign") else ""), key="d"),
            _step("Limiting neutral axis depth", "xu,max = (xu,max/d) x d",
                  f"{ratio} x {_n(d)}", xu_max, "mm", "Cl. 38.1", f"xu,max/d = {ratio} for Fe{fy}.",
                  key="xuMax"),
            mulim_step,
            _step("Section type", "Compare Mu with Mu,lim", f"Mu = {_n(mu)} kN.m "
                  f"{'>' if result['isDoubly'] else '<='} Mu,lim = {_n(mu_lim)} kN.m",
                  None, "", None,
                  "Doubly reinforced: compression steel needed." if result["isDoubly"]
                  else "Singly reinforced: tension steel only."),
        ],
    })

    # 2. Flexural steel ---------------------------------------------------
    flex: list[dict[str, Any]] = []
    if geo and not result["isDoubly"]:
        xu_d = result.get("xu")
        in_flange = xu_d is not None and xu_d <= geo["Df"] * (1 + 1e-9)
        flex += [
            _step("Neutral axis depth for Mu", "Solve Mu = moment of the concrete block at xu",
                  None, xu_d, "mm", "Annex G-2.2",
                  f"xu <= Df = {_n(geo['Df'],0)} mm: neutral axis in the flange, the section acts as a "
                  f"rectangle of width bf = {_n(geo['bf'],0)} mm." if in_flange else
                  f"xu > Df = {_n(geo['Df'],0)} mm: neutral axis in the web.", key="xuDesign"),
            _step("Tension steel required", "Ast = C / (0.87 fy), C = concrete compression at xu",
                  None, result["astTotal"], "mm2", "Annex G-2.2", key="astTotal"),
        ]
    elif not result["isDoubly"]:
        flex.append(_step(
            "Tension steel required",
            "Ast = (0.5 fck/fy) [1 - sqrt(1 - 4.6 Mu / (fck b d^2))] b d",
            f"(0.5 x {fck}/{fy}) [1 - sqrt(1 - 4.6 x {_n(mu)}x10^6 / ({fck} x {_n(b,0)} x {_n(d)}^2))] x {_n(b,0)} x {_n(d)}",
            result["astTotal"], "mm2", "Annex G-1.1(b)", key="astTotal"))
    else:
        m2 = mu - mu_lim
        flex += [
            _step("Balanced tension steel", "Ast1 = C,lim / (0.87 fy), C,lim = concrete compression at xu,max",
                  None, result["ast1"], "mm2", "Annex G-2.2", key="ast1") if geo else
            _step("Balanced tension steel", "Ast1 = Mu,lim / (0.87 fy (d - 0.42 xu,max))",
                  f"{_n(mu_lim)}x10^6 / (0.87 x {fy} x ({_n(d)} - 0.42 x {_n(xu_max)}))",
                  result["ast1"], "mm2", "Annex G-1.2", key="ast1"),
            _step("Moment for compression steel", "Mu2 = Mu - Mu,lim", f"{_n(mu)} - {_n(mu_lim)}",
                  m2, "kN.m", "Annex G-1.2"),
            _step("Stress in compression steel", "fsc from d'/d (SP-16 Table A)", None,
                  result["fsc"], "N/mm2", "Annex G-1.2", key="fsc"),
            _step("Stress in concrete at steel level", "fcc = 0.447 fck", f"0.447 x {fck}",
                  result["fcc"], "N/mm2", "Cl. 38.1", key="fcc"),
            _step("Compression steel required", "Asc = Mu2 / ((fsc - fcc)(d - d'))",
                  f"{_n(m2)}x10^6 / (({_n(result['fsc'])} - {_n(result['fcc'])}) x ({_n(d)} - {_n((result.get('redesign') or {}).get('dPrimeDesign') or inputs.get('dPrime') or 40,0)}))",
                  result["asc"], "mm2", "Annex G-1.2", key="asc"),
            _step("Additional tension steel", "Ast2 = Asc (fsc - fcc) / (0.87 fy)",
                  f"{_n(result['asc'])} x ({_n(result['fsc'])} - {_n(result['fcc'])}) / (0.87 x {fy})",
                  result["ast2"], "mm2", "Annex G-1.2", key="ast2"),
            _step("Total tension steel required", "Ast = Ast1 + Ast2",
                  f"{_n(result['ast1'])} + {_n(result['ast2'])}", result["astTotal"], "mm2", key="astTotal"),
        ]
    ast_min = 0.85 * b * d / fy
    flex += [
        _step("Minimum tension steel", "Ast,min = 0.85 b d / fy", f"0.85 x {_n(b,0)} x {_n(d)} / {fy}",
              ast_min, "mm2", "Cl. 26.5.1.1(a)"),
        _step("Maximum tension steel", "Ast,max = 0.04 b D", f"0.04 x {_n(b,0)} x {_n(D,0)}",
              0.04 * b * D, "mm2", "Cl. 26.5.1.1(b)"),
    ]
    sections.append({"title": "Flexural reinforcement", "steps": flex})

    # 3. Bars provided and capacity --------------------------------------
    t = result.get("tensionBars") or {}
    ps = result.get("providedSection")
    prov: list[dict[str, Any]] = []
    if t.get("fits"):
        prov.append(_step("Tension bars provided", None, t.get("notation"), t["totalArea"], "mm2",
                          None, t.get("selectionNote")))
    else:
        prov.append(_step("Tension bars provided", None, "No arrangement found", None, "", None,
                          "No constructible bar arrangement up to 3 layers. Revise the section."))
    cb = result.get("compressionBars") or {}
    if cb.get("fits"):
        prov.append(_step("Compression bars provided", None, cb.get("notation"), cb["totalArea"], "mm2",
                          None, cb.get("selectionNote")))
    opp = (result.get("checks") or {}).get("torsionOppositeSteel")
    if opp:
        obars = result.get("compressionBars") or result.get("topBars") or {}
        prov.append(_step("Opposite-face bars for twisting", None, obars.get("notation"), obars.get("totalArea"), "mm2",
                          "Cl. 41.4.2.1", f"Moment of resistance {_n(opp['provided'])} kN.m, needs {_n(opp['required'])} kN.m."))
    if ps:
        asc_term = ""
        if ps["ascProvided"]:
            asc_term = " - (fsc - fcc) Asc"
        if geo:
            prov += [
                _step("Actual effective depth", "d = centroid of bars provided", None, ps["dProvided"], "mm"),
                _step("Neutral axis depth (provided steel)",
                      "Concrete compression = 0.87 fy Ast" + asc_term, None, ps["xu"], "mm", "Annex G-2.2",
                      ("In the flange (xu <= Df). " if ps["xu"] <= geo["Df"] * (1 + 1e-9) else "In the web (xu > Df). ")
                      + ("OK: xu <= xu,max (under-reinforced)." if ps["xu"] <= ps["xuMax"] * (1 + 1e-9)
                         else f"Not OK: xu > xu,max = {_n(ps['xuMax'])} mm (over-reinforced)."), key="xuProvided"),
                _step("Moment of resistance", "Mu,R = moment of the concrete block about the tension steel" +
                      (" + (fsc - fcc) Asc (d - d')" if ps["ascProvided"] else ""),
                      None, ps["muR"], "kN.m", "Annex G-2.2",
                      f"{'OK' if mu <= ps['muR'] * (1 + 1e-9) else 'Not OK'}: Mu = {_n(mu)} kN.m "
                      f"{'<=' if mu <= ps['muR'] * (1 + 1e-9) else '>'} Mu,R.", key="muR"),
            ]
            ps = None
    if ps:
        prov += [
            _step("Actual effective depth", "d = centroid of bars provided", None, ps["dProvided"], "mm"),
            _step("Neutral axis depth (provided steel)",
                  "xu = (0.87 fy Ast" + asc_term + ") / (0.36 fck b)",
                  f"(0.87 x {fy} x {_n(ps['astProvided'])}" +
                  (f" - ... x {_n(ps['ascProvided'])}" if ps["ascProvided"] else "") +
                  f") / (0.36 x {fck} x {_n(b,0)})",
                  ps["xu"], "mm", "Cl. 38.1",
                  "OK: xu <= xu,max (under-reinforced)." if ps["xu"] <= ps["xuMax"] * (1 + 1e-9)
                  else f"Not OK: xu > xu,max = {_n(ps['xuMax'])} mm (over-reinforced).", key="xuProvided"),
            _step("Moment of resistance", "Mu,R = 0.87 fy Ast1 d (1 - Ast1 fy/(b d fck))" +
                  (" + (fsc - fcc) Asc (d - d')" if ps["ascProvided"] else ""),
                  None, ps["muR"], "kN.m", "Annex G-1.1(b)",
                  f"{'OK' if mu <= ps['muR'] * (1 + 1e-9) else 'Not OK'}: Mu = {_n(mu)} kN.m "
                  f"{'<=' if mu <= ps['muR'] * (1 + 1e-9) else '>'} Mu,R.", key="muR"),
        ]
    sections.append({"title": "Reinforcement provided and capacity", "steps": prov})

    # 4. Shear ------------------------------------------------------------
    sh = result.get("shear")
    if sh:
        st = [
            _step("Equivalent shear stress", "tau_ve = Ve / (b d)",
                  f"{_n(tor['ve'])}x10^3 / ({_n(b,0)} x {_n(sh['d'])})", sh["tauV"], "N/mm2", "Cl. 41.3.1", key="tauV")
            if tor else
            _step("Nominal shear stress", "tau_v = Vu / (b d)", f"{_n(sh['vu'])}x10^3 / ({_n(b,0)} x {_n(sh['d'])})",
                  sh["tauV"], "N/mm2", "Cl. 40.1", key="tauV"),
            _step("Maximum shear stress", "tau_c,max (Table 20)", f"M{fck}", sh["tauCMax"], "N/mm2",
                  "Cl. 40.2.3, Table 20",
                  "OK: section adequate." if sh["tauV"] <= sh["tauCMax"]
                  else "Not OK: increase b or D.", key="tauCMax"),
            _step("Tension steel ratio", "pt = 100 Ast / (b d)", f"100 x {_n(result['astTotal'])} / ({_n(b,0)} x {_n(sh['d'])})",
                  sh["pt"], "%", None, key="pt"),
            _step("Design shear strength of concrete", "tau_c (Table 19)", f"M{fck}, pt = {_n(sh['pt'],2)}%",
                  sh["tauC"], "N/mm2", "Table 19", key="tauC"),
        ]
        if sh.get("spacingAdopted") is not None:
            fyv = sh.get("fyv", min(fy, 415))
            st.append(_step("Stirrup steel design strength", "fyv <= 415 N/mm2", None, fyv, "N/mm2", "Cl. 40.4"))
            st.append(_step("Stirrup area", "Asv = legs x pi/4 x phi_st^2",
                            f"{sh['legs']} x pi/4 x {sh['stirrupDia']}^2", sh["asv"], "mm2"))
            if sh.get("vus") is not None and inputs.get("ductile"):
                st.append(_step("Shear carried by stirrups", "Vus = Ve (concrete not counted)" if tor else "Vus = Vu (concrete not counted)",
                                f"{_n(sh['tauV'],3)} x {_n(b,0)} x {_n(sh['d'])} / 10^3",
                                sh["vus"], "kN", "IS 13920 Cl. 6.3.4",
                                "In an earthquake-resisting frame the stirrups carry all the shear.", key="vus"))
            elif sh.get("vus") is not None:
                st.append(_step("Shear carried by stirrups", "Vus = (tau_v - tau_c) b d",
                                f"({_n(sh['tauV'],3)} - {_n(sh['tauC'],3)}) x {_n(b,0)} x {_n(sh['d'])} / 10^3",
                                sh["vus"], "kN", "Cl. 40.4(a)", key="vus"))
            if sh.get("vus"):
                st.append(_step("Spacing for strength", "Sv = 0.87 fyv Asv d / Vus",
                                f"0.87 x {fyv} x {_n(sh['asv'])} x {_n(sh['d'])} / ({_n(sh['vus'])}x10^3)",
                                0.87 * fyv * sh["asv"] * sh["d"] / (sh["vus"] * 1000), "mm", "Cl. 40.4(a)"))
            st += [
                _step("Spacing for minimum shear steel", "Sv = 0.87 fyv Asv / (0.4 b)",
                      f"0.87 x {fyv} x {_n(sh['asv'])} / (0.4 x {_n(b,0)})",
                      0.87 * fyv * sh["asv"] / (0.4 * b), "mm", "Cl. 26.5.1.6"),
                _step("Maximum spacing", "Sv,max = min(0.75 d, 300)", f"min(0.75 x {_n(sh['d'])}, 300)",
                      sh["maxSpacingClause"], "mm", "Cl. 26.5.1.5"),
                *_torsion_stirrup_steps(tor, fyv),
                *([_step("Spacing to hold compression bars", "Sv <= min(b, 16 x smallest bar, 300)", None,
                         sh["compressionLinkLimit"], "mm", "Cl. 26.5.1.2, 26.5.3.2(c)", key="compressionLinks")]
                  if sh.get("compressionLinkLimit") else []),
                *([_step("Spacing needed at the support section", None, None, sh["supportSectionLimit"], "mm", None,
                         "The same spacing is used along the beam.", key="supportSpacing")]
                  if sh.get("supportSectionLimit") else []),
                _step("Stirrups provided", None, sh["notation"], sh["spacingAdopted"], "mm c/c", None,
                      sh.get("designBasis"), key="spacingAdopted"),
            ]
        sections.append({"title": "Shear", "steps": st})

    # 5. Deflection -------------------------------------------------------
    dc = (result.get("checks") or {}).get("deflection")
    if dc and dc.get("breakdown"):
        bd = dc["breakdown"]
        sections.append({"title": "Deflection (span/depth)", "steps": [
            _step("Basic span/depth ratio", None, bd["supportType"].replace("_", " "), bd["basicRatio"], "",
                  "Cl. 23.2.1(a)"),
            *([_step("Long span factor", "10 / span, for spans over 10 m", f"10 / {_n(bd['span'],2)}",
                     bd["spanFactor"], "", "Cl. 23.2.1(b)", key="spanFactor")] if bd.get("spanFactor", 1) != 1 else []),
            _step("Steel stress at service", "fs = 0.58 fy (Ast,req / Ast,prov)", None, bd["fs"], "N/mm2",
                  "Cl. 23.2.1(c), Fig. 4"),
            *([_step("Flanged beam factor", "0.8 at bw/bf <= 0.3, linear to 1.0 at bw/bf = 1",
                     f"bw/bf = {_n(b / geo['bf'],2)}", bd.get("flangeFactor"), "", "Cl. 23.2.1(e)",
                     "pt and pc below are based on bf x d.")] if geo else []),
            _step("Tension modification factor", "Mt (Fig. 4)", f"pt = {_n(bd['pt'],2)}%, fs = {_n(bd['fs'])}",
                  bd["modificationFactorTension"], "", "Fig. 4"),
            _step("Compression modification factor", "Mc (Fig. 5)", f"pc = {_n(bd['pc'],2)}%",
                  bd["modificationFactorCompression"], "", "Fig. 5"),
            _step("Allowable L/d", "basic x " + ("span factor x " if bd.get("spanFactor", 1) != 1 else "") +
                  ("flange factor x " if geo else "") + "Mt x Mc", None, bd["allowableLd"], "", None, key="allowableLd"),
            _step("Actual L/d", "L / d", f"{_n(bd['span'],2)}x10^3 / {_n(bd['d'])}", bd["actualLd"], "", None,
                  "OK." if dc["status"] == "SAFE" else dc.get("message") or "Not OK: increase depth.", key="actualLd"),
        ]})

    # 6. Development length -----------------------------------------------
    dl = (result.get("checks") or {}).get("developmentLengthTension")
    if dl and dl.get("breakdown"):
        bk = dl["breakdown"]
        ld = bk.get("ld") or dl["required"]
        tau_bd = bk["barDia"] * 0.87 * fy / (4 * ld) if ld else None
        verdict_note = dl.get("message") or ("OK." if dl["status"] == "SAFE" else "Detailing review required.")
        dsteps = [
            _step("Design bond stress", "tau_bd (Cl. 26.2.1.1) x 1.6 for deformed bars", f"M{fck}",
                  tau_bd, "N/mm2", "Cl. 26.2.1.1"),
            _step("Development length", "Ld = phi (0.87 fy) / (4 tau_bd)",
                  f"{bk['barDia']} x 0.87 x {fy} / (4 x {_n(tau_bd,2)})", ld, "mm", "Cl. 26.2.1", key="ld"),
        ]
        method = bk.get("method", "full")
        if method == "simple":
            dsteps += [
                _step("Embedment into support", "(support width - cover) + 8 phi >= Ld/3",
                      f"({_n(bk['supportWidth'],0)} - {_n(bk['cover'],0)}) + {_n(bk['bendAnchorageValue'],0)}",
                      bk["embedment"], "mm", "Cl. 26.2.3.3(b)", f"Ld/3 = {_n(ld / 3,0)} mm."),
                _step("Anchorage beyond support centre", "L0 = (support width/2 - cover) + 8 phi",
                      f"({_n(bk['supportWidth'],0)}/2 - {_n(bk['cover'],0)}) + {_n(bk['bendAnchorageValue'],0)}",
                      bk["l0"], "mm", "Cl. 26.2.3.3(c)"),
                _step("Limit on Ld at simple support", "1.3 M1 / V + L0",
                      f"1.3 x {_n(bk['m1'])}x10^6 / ({_n(bk['vu'])}x10^3) + {_n(bk['l0'],0)}",
                      bk["limit"], "mm", "Cl. 26.2.3.3(c)",
                      "M1: moment of resistance of the bars reaching the support. " + verdict_note, key="ldLimit"),
            ]
        elif method == "continuous":
            dsteps.append(_step("Embedment into support", ">= Ld/3; bars continue into the next span",
                                None, bk["embedment"], "mm", "Cl. 26.2.3.3(a)", dl.get("note")))
        else:
            dsteps.append(_step("Anchorage available", "(support width - cover) + 8 phi (90 deg bend)",
                                f"({_n(bk['supportWidth'],0)} - {_n(bk['cover'],0)}) + {_n(bk['bendAnchorageValue'],0)}",
                                dl["provided"], "mm", "Cl. 26.2.2.1", verdict_note))
        if bk.get("piLimit") is not None:
            dsteps.append(_step("Limit on Ld at the point of zero moment", "M1 / V + L0, L0 = max(d, 12 phi)",
                                f"{_n(bk['m1'])}x10^6 / ({_n(bk['vu'])}x10^3) + {_n(bk['piL0'],0)}", bk["piLimit"], "mm",
                                "Cl. 26.2.3.3(c)", "V is taken as the support shear, on the safe side. " +
                                ("OK." if ld <= bk["piLimit"] else "Not OK: use smaller bars."), key="piLimit"))
        sections.append({"title": "Development length (top bars)" if inputs.get("supportType") == "cantilever"
                         else "Development length (bottom bars)", "steps": dsteps})

    # Detailing and durability limits ------------------------------------------
    ch = result.get("checks") or {}

    def verdict_of(c):
        return "OK." if c["status"] == "SAFE" else c.get("message") or "Not OK."
    lim: list[dict[str, Any]] = []
    if ch.get("nominalCover"):
        c = ch["nominalCover"]
        lim.append(_step("Cover for the exposure", f"cover >= {_n(c['required'],0)} mm", inputs["exposure"].replace("_", " "),
                         c["provided"], "mm", "Cl. 26.4.2, Table 16", verdict_of(c), key="nominalCover"))
    if ch.get("concreteGrade"):
        c = ch["concreteGrade"]
        lim.append(_step("Concrete grade", f"fck >= {_n(c['required'],0)}", None, c["provided"], "N/mm2",
                         "Table 5" if inputs.get("exposure") else "Cl. 6.1.2", verdict_of(c), key="concreteGrade"))
    if ch.get("barSpacingMax"):
        c = ch["barSpacingMax"]
        lay = result["tensionBars"]["layers"][0]
        lim.append(_step("Clear gap between tension bars", "(b - 2c - 2 phi_st - n phi) / (n - 1)",
                         f"({_n(b,0)} - 2 x {_n(inputs['cover'],0)} - 2 x {_n(phi_st,0)} - {lay['count']} x {lay['diameter']}) / {lay['count'] - 1}",
                         c["provided"], "mm", "Cl. 26.3.3, Table 15",
                         f"Limit {_n(c['required'],0)} mm for Fe{fy}. " + verdict_of(c), key="barGap"))
    side = result.get("sideFaceBars")
    if side:
        lim.append(_step("Side-face steel", "0.1% of the web area, half on each face", f"0.001 x {_n(b,0)} x {_n(D,0)}",
                         side["required"], "mm2", "Cl. 26.5.1.7(b)" if tor else "Cl. 26.5.1.3", f"Provide {side['notation']}.", key="sideFace"))
    if ch.get("lateralStability"):
        c = ch["lateralStability"]
        k = "min(25 b, 100 b^2/d)" if inputs.get("supportType") == "cantilever" else "min(60 b, 250 b^2/d)"
        lim.append(_step("Longest length without sideways support", k, None, c["required"], "mm", "Cl. 23.3",
                         f"This beam: {_n(c['provided'],0)} mm. " + verdict_of(c), key="lateral"))
    if lim:
        sections.append({"title": "Detailing and durability limits", "steps": lim})

    # 7. Ductile detailing ---------------------------------------------------
    du = result.get("ductile")
    if du:
        ch = result["checks"]
        dd = (result.get("providedSection") or {}).get("dProvided") or d
        end = ch["ductileHoopSpacingEnd"]
        sections.append({"title": "Ductile detailing (IS 13920:2016)", "steps": [
            _step("Width and proportions", "b >= 200 mm; b/D >= 0.3", f"b = {_n(b,0)} mm; b/D = {_n(b / D,2)}",
                  None, "", "Cl. 6.1"),
            _step("Minimum steel ratio, each face", "rho,min = 0.24 sqrt(fck) / fy",
                  f"0.24 x sqrt({fck}) / {fy}", du["rhoMin"] * 100, "%", "Cl. 6.2"),
            _step("Minimum steel area, each face", "As,min = rho,min b d",
                  f"{du['rhoMin']:.5f} x {_n(b,0)} x {_n(dd)}", du["minAreaPerFace"], "mm2", "Cl. 6.2",
                  key="ductileMinArea"),
            _step("Bars provided", "At least 2 bars >= 12 mm top and bottom",
                  f"Bottom {(result.get('tensionBars') or {}).get('notation') or '-'}; top "
                  f"{(result.get('compressionBars') or result.get('topBars') or {}).get('notation') or '-'}",
                  None, "", "Cl. 6.2"),
            _step("End-zone hoop spacing", "s <= min(d/4, 6 x smallest bar, 100)", None, end["provided"], "mm",
                  "Cl. 6.3", end.get("note"), key="ductileEndSpacing"),
            _step("End-zone length", "2d from each joint face", f"2 x {_n(dd)}", du["endZoneLength"], "mm", "Cl. 6.3"),
            _step("Hoop spacing elsewhere", "s <= d/2", f"{_n(dd)} / 2 = {_n(dd / 2)}", du["midSpacing"], "mm",
                  "Cl. 6.3", key="ductileMidSpacing"),
            _step("Hoops provided", None, du["notation"], None, ""),
        ]})
        cap = (lo or {}).get("capacityShear")
        ch = (result.get("checks") or {}).get("ductileJointFaceSteel") or {}
        if cap:
            sections[-1]["steps"] += [
                _step("Joint-face steel", "Bottom >= 1/2 top at face; any section >= 1/4 top at face",
                      None, ch.get("provided"), "mm2", "Cl. 6.2", ch.get("note")),
                _step("Gravity shear (seismic case)", "1.2 (DL + LL) Lc / 2",
                      f"1.2 x ({_n(lo['gk'],2)} + {_n(lo['qk'],2)}) x {_n(cap['clearSpan'],2)} / 2",
                      cap["gravityShear"], "kN", "Cl. 6.3.3"),
                _step("Sway shear from plastic hinges", "1.4 (Ms + Mh) / Lc",
                      f"1.4 x ({_n(cap['msagging'])} + {_n(cap['mhogging'])}) / {_n(cap['clearSpan'],2)}",
                      cap["swayShear"], "kN", "Cl. 6.3.3",
                      "Ms, Mh: sagging and hogging moments of resistance of the bars provided."),
                _step("Capacity-design shear", "Vu = gravity + sway", None, cap["vu"], "kN", "Cl. 6.3.3",
                      f"Stirrups and hoops designed for {_n(lo['designShear'])} kN.", key="capacityShear"),
            ]

    # Support section ---------------------------------------------------------
    sup = result.get("supportSection")
    if sup:
        ps = sup.get("providedSection") or {}
        top = sup.get("topBars") or {}
        bot = sup.get("bottomBars") or {}
        sup_mu = (sup.get("torsion") or {}).get("me1") or sup["mu"]
        sections.append({"title": "Support section (hogging moment)", "steps": [
            _step("Design moment at support", None, sup["label"], sup["mu"], "kN.m", "Cl. 22.5"),
            *([_step("Equivalent moment with twisting", "Me1 = Mu + Mt",
                     f"{_n(sup['mu'])} + {_n(sup['torsion']['mt'])}", sup["torsion"]["me1"], "kN.m", "Cl. 41.4.2")]
              if sup.get("torsion") else []),
            _step("Section", "Slab in tension: rectangle of the web width", f"b = {_n(b,0)} mm", None, "",
                  "Cl. 23.1.2" if geo else None),
            _step("Limiting moment of resistance", "Mu,lim = 0.36 fck b xu,max (d - 0.42 xu,max)", None,
                  sup["muLim"], "kN.m", "Annex G-1.1(c)",
                  "Doubly reinforced: compression steel needed." if sup["isDoubly"] else "Singly reinforced."),
            _step("Top steel required", None, None, sup["astTotal"], "mm2", "Annex G-1.1(b)", key="supportAst"),
            _step("Top bars provided at support", None, top.get("notation") or "No arrangement found",
                  top.get("totalArea"), "mm2"),
            _step("Bottom bars at support", None, bot.get("notation") or "-", bot.get("totalArea"), "mm2", None,
                  "Act as compression steel at the support."),
            _step("Moment of resistance", None, None, ps.get("muR"), "kN.m", "Annex G-1.1(b)",
                  (f"{'OK' if ps.get('muR') and sup_mu <= ps['muR'] * (1 + 1e-9) else 'Not OK'}: "
                   f"{'Me1' if sup.get('torsion') else 'Mu'} = {_n(sup_mu)} kN.m."), key="supportMuR"),
        ]})

    crack = result.get("crack")
    if crack:
        sections.append({"title": "Crack width", "steps": crack_steps(
            crack, "Ms = Me1 / 1.5" if tor else "Ms = Mu / 1.5", crack["factoredMoment"], bool(geo), b)})

    explain(sections)
    return sections


def _torsion_stirrup_steps(tor: dict[str, Any] | None, fyv: float) -> list[dict[str, Any]]:
    st = (tor or {}).get("stirrups")
    if not st:
        return []
    steps = [_step("Core between corner bars", "b1 x d1, centre to centre", f"b1 = {_n(st['b1'],0)}, d1 = {_n(st['d1'],0)} mm",
                   None, "", "Cl. 41.4.3")]
    if st.get("governsStrength"):
        steps.append(_step(
            "Spacing for shear and twisting", "Sv = Asv 0.87 fyv / (Tu / (b1 d1) + Vu / (2.5 d1))",
            f"{_n(st['asvOuter'])} x 0.87 x {_n(fyv,0)} / ({_n(tor['tu'])}x10^6 / ({_n(st['b1'],0)} x {_n(st['d1'],0)}) + "
            f"{_n(tor['vu'])}x10^3 / (2.5 x {_n(st['d1'],0)}))",
            st["spacingStrength"], "mm", "Cl. 41.4.3", "Counts only the two outer legs.", key="torsionSpacing"))
    steps.append(_step("Maximum spacing with twisting", "min(x1, (x1 + y1)/4, 300)",
                       f"x1 = {_n(st['x1'],0)}, y1 = {_n(st['y1'],0)}", st["spacingLimit"], "mm", "Cl. 26.5.1.7(a)",
                       "x1, y1: short and long sides of the closed stirrup.", key="torsionMaxSpacing"))
    return steps


def _point_load_steps(lo: dict[str, Any]) -> list[dict[str, Any]]:
    L, pts, sup = lo["span"], lo["points"], lo["supportType"]
    steps = [_step(f"Point load {i}", "Pu = 1.5 (dead + live)", f"1.5 x ({_n(p['dead'],2)} + {_n(p['live'],2)})", p["pu"],
                   "kN", "Table 18", f"At {_n(p['at'],2)} m from the {'support' if sup == 'cantilever' else 'left support'}.")
             for i, p in enumerate(pts, start=1)]
    if sup == "continuous":
        note = ("Worst placing of the live load (Cl. 22.4.1) on five equal spans carrying the same loads "
                "(elastic analysis). Tables 12 and 13 do not cover point loads.")
        return steps + [
            _step("Span moment, largest", None, None, lo["muSagging"], "kN.m", "Cl. 22.4", note, key="muSagging"),
            _step(f"Support moment, {lo['supLabel']}", None, None, lo["muHogging"], "kN.m", "Cl. 22.4", key="muHogging"),
            _step("Shear at support", None, None, lo["vu"], "kN", "Cl. 22.4", key="vu"),
        ]
    if sup == "cantilever":
        return steps + [
            _step("Support moment (hogging)", "Mu = wu L^2 / 2 + sum of Pu a",
                  f"{_n(lo['wu'],2)} x {_n(L,2)}^2 / 2 + " + " + ".join(f"{_n(p['pu'])} x {_n(p['at'],2)}" for p in pts),
                  lo["muHogging"], "kN.m", None, key="muHogging"),
            _step("Shear at support", "Vu = wu L + sum of Pu",
                  f"{_n(lo['wu'],2)} x {_n(L,2)} + " + " + ".join(_n(p["pu"]) for p in pts), lo["vu"], "kN", key="vu"),
        ]
    x = lo["xMax"]
    left = [p for p in pts if p["at"] < x - 1e-9]
    return steps + [
        _step("Reaction at left support", "RA = wu L / 2 + sum of Pu (L - a) / L",
              f"{_n(lo['wu'],2)} x {_n(L,2)} / 2 + "
              + " + ".join(f"{_n(p['pu'])} x {_n(L - p['at'],2)} / {_n(L,2)}" for p in pts), lo["ra"], "kN", key="ra"),
        _step("Reaction at right support", "RB = total load - RA", None, lo["rb"], "kN", key="rb"),
        _step("Shear at support", "Vu = larger of RA and RB", None, lo["vu"], "kN", key="vu"),
        _step("Largest span moment", "Mu = RA x - wu x^2 / 2 - Pu (x - a) for loads left of x",
              f"{_n(lo['ra'],2)} x {_n(x,2)} - {_n(lo['wu'],2)} x {_n(x,2)}^2 / 2"
              + "".join(f" - {_n(p['pu'])} x {_n(x - p['at'],2)}" for p in left),
              lo["muSagging"], "kN.m", None, f"Largest at x = {_n(x,2)} m from the left support, where the shear changes "
              "sign.", key="muSagging"),
    ]


def _earthquake_steps(lo: dict[str, Any]) -> list[dict[str, Any]]:
    eq, L = lo["earthquake"], lo["span"]
    steps = []
    if eq["source"] == "estimate":
        steps = [
            _step("Building period", "smaller of 0.075 h^0.75 and 0.09 h / sqrt(d)",
                  f"h = {_n(eq['height'],1)} m, d = {_n(eq['base'],1)} m: {_n(eq['tBare'],2)} s and {_n(eq['tInfill'],2)} s",
                  eq["period"], "s", "IS 1893 Cl. 7.6.2"),
            _step("Earthquake coefficient", "Ah = (Z / 2) (I / R) (Sa/g)",
                  f"({eq['Z']:g} / 2) x ({eq['I']:g} / {eq['R']:g}) x {_n(eq['sa'],2)}", eq["ahUsed"] * 100, "% of weight",
                  "IS 1893 Cl. 6.4.2", f"Zone {eq['zone']}, {eq['soil']} soil. Not less than {eq['ahMin'] * 100:g}% (Table 7)."),
            _step("Weight carried by this frame", "floor weight x frame spacing x frame length x storeys",
                  f"{_n(eq['floorWeight'],0)} kN per floor x {eq['storeys']}", eq["weight"], "kN", "IS 1893 Cl. 7.4"),
            _step("Base shear", "Vb = Ah W", f"{_n(eq['ahUsed'] * 100,2)}% x {_n(eq['weight'],0)}", eq["vb"], "kN",
                  "IS 1893 Cl. 7.6.1"),
            _step("Earthquake moment at beam ends", "ME = (V above + V below) h / (4 bays)",
                  f"({_n(eq['above'])} + {_n(eq['below'])}) x {_n(eq['storeyHeight'],2)} / (4 x {eq['bays']})", eq["me"], "kN.m",
                  "Portal method", f"At floor {eq['level']}, the worst one. An estimate for a regular building: confirm it with a "
                  "frame analysis."),
        ]
    else:
        steps = [_step("Earthquake moment at beam ends", None, "Entered, from a frame analysis", eq["me"], "kN.m", "IS 1893")]
    steps += [_step(f"With earthquake: {c['name'].replace('±', '+/-')}", None,
                    f"sagging {_n(c['sagging'])}, hogging {_n(c['hogging'])} kN.m, shear {_n(c['shear'])} kN", None, "",
                    "IS 456 Table 18") for c in eq["combinations"]]
    governs = "The earthquake governs." if lo["muHogging"] > eq["gravity"]["muHogging"] else "Gravity loads govern."
    return steps + [
        _step("Design sagging moment", "largest of all combinations", None, lo["muSagging"], "kN.m", None,
              f"Gravity alone: {_n(eq['gravity']['muSagging'])}."),
        _step("Design hogging moment", "largest of all combinations", None, lo["muHogging"], "kN.m", None,
              f"Gravity alone: {_n(eq['gravity']['muHogging'])}. {governs}"),
        _step("Design shear with earthquake", "largest of all combinations", None, lo["vu"], "kN", None,
              f"Gravity alone: {_n(eq['gravity']['vu'])}."),
    ]


def crack_steps(r: dict[str, Any], moment: str = "Ms = Mu / 1.5", mu: float | None = None, flanged: bool = False,
                b: float = 1000) -> list[dict[str, Any]]:
    """Annex F steps from a crack_width() result; used for beams and slabs."""
    h, d, x = r["h"], r["d"], r["x"]
    return [
        _step("Moment under everyday loads", moment, f"{_n(mu)} / 1.5" if mu else None, r["ms"], "kN.m", "Annex F",
              "The 1.5 load factor is taken off.", key="crackMs"),
        _step("Modular ratio for cracking", "m = Es / (0.5 x 5000 sqrt(fck))", None, r["m"], "", "Annex F"),
        _step("Neutral axis, cracked section", None if flanged else "b x^2 / 2 = m As (d - x)", None, x, "mm", "Annex F"),
        _step("Steel stress under everyday loads", "fs = m Ms (d - x) / Icr",
              f"{_n(r['m'])} x {_n(r['ms'])}x10^6 x ({_n(d)} - {_n(x)}) / {_n(r['icr'] / 1e6)}x10^6", r["fs"], "N/mm2"),
        _step("Average strain at the face", "em = fs (h - x) / (Es (d - x)) - b (h - x)^2 / (3 Es As (d - x))", None,
              r["em"] * 1000, "x 10^-3", "Annex F", "The second part is the help from concrete between cracks."),
        _step("Distance to the nearest bar", "acr", None, r["acr"], "mm", "Annex F",
              "From the worst point on the face to the surface of the nearest bar."),
        _step("Crack width", "wcr = 3 acr em / (1 + 2 (acr - Cmin) / (h - x))",
              f"3 x {_n(r['acr'])} x {_n(r['em'], 5)} / (1 + 2 x ({_n(r['acr'])} - {_n(r['cmin'],0)}) / ({_n(h,0)} - {_n(x)}))",
              r["width"], "mm", "Annex F", f"General limit {r['limit']:g} mm; {r['advised']:g} mm suggested for these surroundings (Cl. 35.3.2).",
              key="crackWidth"),
    ]


def _load_steps(lo: dict[str, Any], inputs: dict[str, Any]) -> list[dict[str, Any]]:
    L, final = lo["span"], lo
    if lo.get("earthquake"):  # the steps up to there are for gravity loads alone
        lo = {**lo, **lo["earthquake"]["gravity"]}
    steps = [
        _step("Self-weight of beam", "25 kN/m3 x b x (D - Df)" if lo.get("selfWeight") and inputs.get("Df")
              and inputs.get("sectionType") in ("T", "L") else "25 kN/m3 x b x D",
              None, lo["selfWeight"], "kN/m", "IS 875-1"),
        _step("Dead load", "gk = dead load + self-weight", f"{_n(lo['deadLoad'],2)} + {_n(lo['selfWeight'],2)}",
              lo["gk"], "kN/m"),
        _step("Live load", "qk", None, lo["qk"], "kN/m"),
        _step("Factored load", "wu = 1.5 (gk + qk)", f"1.5 x ({_n(lo['gk'],2)} + {_n(lo['qk'],2)})",
              lo["wu"], "kN/m", "Table 18", key="wu"),
    ]
    sup = lo["supportType"]
    pts = lo.get("points")
    if lo.get("analysis"):
        a = lo["analysis"]
        note = "Largest of all load combinations and live load arrangements, from the frame analysis of the building."
        return steps + [
            _step("Largest moment in the span", "Mu", None, a["sagging"], "kN.m", "Cl. 22.4", note, key="muSagging"),
            _step("Largest moment at the support", "Mu", None, a["hogging"], "kN.m", "Cl. 22.4, 22.6.1", "At the face of the column.", key="muHogging"),
            _step("Largest shear at the support", "Vu", None, a["shear"], "kN", "Cl. 22.4", key="vu"),
        ]
    if pts:
        steps += _point_load_steps(lo)
    elif sup == "continuous":
        c = lo["coefficients"]
        wd, wl = 1.5 * lo["gk"], 1.5 * lo["qk"]
        steps += [
            _step(f"Span moment, {lo['midLabel']}", f"Mu = ({_frac(c['midDL'])} wd + {_frac(c['midLL'])} wl) L^2",
                  f"({_frac(c['midDL'])} x {_n(wd,2)} + {_frac(c['midLL'])} x {_n(wl,2)}) x {_n(L,2)}^2",
                  lo["muSagging"], "kN.m", "Table 12", key="muSagging"),
            _step(f"Support moment, {lo['supLabel']}", f"Mu = -({_frac(c['supDL'])} wd + {_frac(c['supLL'])} wl) L^2",
                  f"({_frac(c['supDL'])} x {_n(wd,2)} + {_frac(c['supLL'])} x {_n(wl,2)}) x {_n(L,2)}^2",
                  lo["muHogging"], "kN.m", "Table 12", key="muHogging"),
            _step("Shear at support", f"Vu = ({c['shearDL']} wd + {c['shearLL']} wl) L",
                  f"({c['shearDL']} x {_n(wd,2)} + {c['shearLL']} x {_n(wl,2)}) x {_n(L,2)}",
                  lo["vu"], "kN", "Table 13", "wd, wl: factored dead and live load per metre. Coefficients "
                  "apply to three or more spans differing by not more than 15%, with uniform loads.", key="vu"),
        ]
    elif sup == "cantilever":
        steps += [
            _step("Support moment (hogging)", "Mu = wu L^2 / 2", f"{_n(lo['wu'],2)} x {_n(L,2)}^2 / 2",
                  lo["muHogging"], "kN.m", None, key="muHogging"),
            _step("Shear at support", "Vu = wu L", f"{_n(lo['wu'],2)} x {_n(L,2)}", lo["vu"], "kN", key="vu"),
        ]
    else:
        steps += [
            _step("Mid-span moment", "Mu = wu L^2 / 8", f"{_n(lo['wu'],2)} x {_n(L,2)}^2 / 8",
                  lo["muSagging"], "kN.m", None, key="muSagging"),
            _step("Shear at support", "Vu = wu L / 2", f"{_n(lo['wu'],2)} x {_n(L,2)} / 2", lo["vu"], "kN",
                  key="vu"),
        ]
    if lo.get("earthquake"):
        steps += _earthquake_steps(final)
    if lo.get("tu"):
        cant = sup == "cantilever"
        steps.append(_step("Twisting moment at support", "Tu = 1.5 t L" if cant else "Tu = 1.5 t L / 2",
                           f"1.5 x {_n(lo['torsionLoad'],2)} x {_n(L,2)}" + ("" if cant else " / 2"), lo["tu"], "kN.m",
                           None, "The supports must be able to hold the beam against twisting.", key="tu"))
    return steps


def _frac(x: float) -> str:
    n = round(1 / x)
    return f"1/{n}" if abs(1 / n - x) < 1e-9 else f"{x:g}"


def tau_c_max(fck: float) -> float:  # re-exported for the report header
    return get_tau_c_max(fck)
