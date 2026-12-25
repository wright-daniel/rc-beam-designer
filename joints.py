"""
joints.py

Where beams meet columns: does the block of concrete they share hold when the
beams hinge in an earthquake, and is there room for all the bars that cross in it.

The joint (IS 13920:2016 Cl. 9.1)
- The bars of the beams pull with 1.25 fy: the top bars on one side and the
  bottom bars on the other. The column pushes back with 1.4 x the bending
  strengths of the same beams over the height between the middles of the storeys;
  at a roof, over half a storey.
- The joint holds 1.5 sqrt(fck) with beams on all four faces, 1.2 with three and
  1.0 with fewer, on its width x the column's depth. A beam counts for a face if it
  covers three quarters of it. The width is the column's, at most the beam's
  width + the column's depth.
- The close ties at the ends of the column go on through the joint; the
  design of the column says so.
Checked against the worked example of an inner joint in IITGN-WB-EQ5 (IIT
Gandhinagar and the World Bank, example 4). The clause itself was not read from
the printed 2016 edition, only through that example and its commentary.
Only for buildings that need earthquake detailing (zones III to V).

Room for the bars
- The bars of a beam must pass between the bars of the column, with the gap of
  IS 456 Cl. 26.3.2 between each other: the bar, or stone of 20 mm + 5. A beam bar
  may touch a column bar.
- Where the bars of two storeys overlap there are twice as many in the column:
  the same gap must stay there, for bars side by side along the face.
This is never a failure, only a warning: a site engineer can bend or bundle bars.

Not covered: beams that meet the column off its middle, the anchorage hooks of a
beam that ends at the column, and that the beams of two ways cross at the same
height, so the bars of one lie a bar lower.
"""

from __future__ import annotations

import math
from typing import Any

GAP = 25          # mm, stone of 20 mm + 5
COVER = 40        # mm, of a column
BEAM_COVER = 30   # mm
PULL, HINGE = 1.25, 1.4
BARS_ACROSS = 20  # beam bars that the thinner side of a column must measure (IS 13920 Cl. 7.1)
NAMES = {"x": "across", "y": "down the plan"}


def area(layers: list[tuple[int, int]]) -> float:
    return sum(n * math.pi / 4 * dia * dia for n, dia in layers)


def meets(m: dict[str, Any], levels: list[int], ways: list[tuple[str, int, float]], strengths: tuple[float, float], bars: dict[str, Any]) -> list[dict[str, Any]]:
    """One end of a beam at a column. ways: (way, side of the column, share of the beam that goes this way)."""
    return [{"id": m["id"], "b": m["b"], "levels": levels, "way": way, "side": side, "share": share, "straight": len(ways) == 1, "sagging": strengths[0], "hogging": strengths[1], **bars}
            for way, side, share in ways]


def _strength(faces: int, fck: float) -> float:
    return (1.5 if faces == 4 else 1.2 if faces == 3 else 1.0) * math.sqrt(fck)


def push(one: list[dict[str, Any]], other: list[dict[str, Any]], height: float, fy: float) -> float:
    """kN across the joint: the bars of the beams on both sides less the shear of the column. The worse way round."""
    def way_round(hog, sag):
        pull = PULL * fy * (sum(m["share"] * area(m["top"]) for m in hog) + sum(m["share"] * area(m["bottom"]) for m in sag)) / 1000
        return pull - HINGE * (sum(m["share"] * m["hogging"] for m in hog) + sum(m["share"] * m["sagging"] for m in sag)) / height
    return max(way_round(one, other), way_round(other, one))


def joint(c: dict[str, Any], ends: list[dict[str, Any]], tall: list[float], foot: float, fck: float, fy: float) -> dict[str, Any] | None:
    """The worst joint of a column. ends: meets() of every beam there; level 0 is the ground. tall: storeys of this column, m."""
    side = {"x": (c["b"], c["D"]), "y": (c["D"], c["b"])}  # b is across the plan, D down it; depth along the beam, width of the face it meets
    worst = None
    for level in sorted({k for m in ends for k in m["levels"]}):
        if level > len(tall):
            continue
        here = [m for m in ends if level in m["levels"]]
        faces = {(m["way"], m["side"]) for m in here if m["straight"] and m["b"] >= 0.75 * side[m["way"]][1]}
        below = foot if level == 0 else tall[level - 1]
        height = (below + tall[level] if level < len(tall) else below) / 2
        for way, (hc, bc) in side.items():
            one, two = ([m for m in here if m["way"] == way and m["side"] == s] for s in (0, 1))
            if not one and not two:
                continue
            wide = min(bc, min(m["b"] for m in one + two) + hc)
            need, can = max(push(one, two, height, fy), 0.0), _strength(len(faces), fck) * wide * hc / 1000
            if worst is None or need / can > worst["use"]:
                worst = {"level": level, "way": way, "faces": len(faces), "need": need, "can": can, "use": need / can}
    return worst


def fits(count: int, dia: float, cage: float, face: float, bars: int, col_dia: float, tie: float) -> int:
    """How many bars of one layer of a beam pass between the bars along the face of a column. cage: mm between the middles of its outer bars."""
    edge = face / 2 - COVER - tie - col_dia / 2
    at = [-edge + 2 * edge * k / (bars - 1) for k in range(bars)]
    free, apart, step, got = (dia + col_dia) / 2, dia + max(dia, GAP), -cage / 2, 0
    while step <= cage / 2 + 1e-6 and got < count:
        hit = next((p for p in at if abs(step - p) < free - 1e-6), None)
        if hit is not None:
            step = hit + free
            continue
        got += 1
        step += apart
    return got


def crowd(c: dict[str, Any], ends: list[dict[str, Any]], bars: dict[str, Any]) -> list[str]:
    """What has no room in a column with these bars, in words. c: b across the plan, D down it. bars: nx along the side down the plan, as designed."""
    out = []
    face = {"x": (c["D"], bars["nx"]), "y": (c["b"], bars["ny"])}  # the face a beam along x or y runs into, and the bars along it
    for way, (wide, n) in face.items():
        worst = None
        for m in ends:
            if m["way"] != way or not m["straight"]:
                continue
            for where in ("top", "bottom"):
                for count, dia in m[where]:
                    got = fits(count, dia, min(m["b"], wide) - 2 * (BEAM_COVER + m["link"]) - dia, wide, n, bars["dia"], bars["tie"])
                    if got < count and (worst is None or count - got > worst[0]):
                        worst = count - got, f"Of the {count} {where} bars of beam {m['id'].split('/')[0]}, side by side, {got or 'none'} pass between the column's bars."
        if worst:
            out.append(worst[1])
    lap = min((wide - 2 * (COVER + bars["tie"]) - bars["dia"]) / (n - 1) - 2 * bars["dia"] for wide, n in face.values())
    if lap < max(GAP, bars["dia"]) - 1e-6:
        out.append(f"Where the column's bars overlap above a floor, only {max(lap, 0):.0f} mm stays between them, and concrete needs {max(GAP, bars['dia'])}.")
    return out


def check(j: dict[str, Any]) -> dict[str, Any]:
    """As a failed check of the column."""
    return {"name": "Joint with the beams", "status": "UNSAFE", "required": round(j["need"]), "provided": round(j["can"]), "unit": "kN"}


def reason(name: str, j: dict[str, Any]) -> str:
    return (f"Where the beams meet column {name} the bars would push {j['need']:.0f} kN through the joint in an earthquake, and it holds {j['can']:.0f} kN "
            "(IS 13920 Cl. 9.1). A bigger column makes the joint larger.")


def todo(rows: list[dict[str, Any]], zone: str) -> dict[str, Any]:
    name = "Joints of beams and columns"
    bad, full = [x for x in rows if x["use"] > 1.0005], [x for x in rows if x["crowded"]]
    if bad:
        return {"name": name, "done": False, "text": f"Too weak in an earthquake at column {', '.join(x['id'] for x in bad[:4])}{' and others' if len(bad) > 4 else ''}. Use bigger columns there."}
    unknown = [x["id"] for x in rows if x["open"]]
    if unknown:
        return {"name": name, "done": False, "text": f"Column {', '.join(unknown[:4])}{' and others' if len(unknown) > 4 else ''} must pass first. Then the joints and the room for the bars can be checked there."}
    strong = "Zone II needs no check of their strength in an earthquake." if zone == "II" else "All are strong enough in an earthquake."
    if full:
        return {"name": name, "done": False, "text": f"{strong} The bars are crowded at {len(full)} of {len(rows)} columns. See the list for what gives more room."}
    return {"name": name, "done": True, "text": f"{strong} The bars have room to cross."}
