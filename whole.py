"""
whole.py

Checks of the building as a whole, next to those of every part: is its shape
even, does one floor give way before the others, does it lean under its own
weight, can it slide or fall over. All from the frame analysis (frame.py) and
the plan; nothing is designed here.

The limits are those of IS 1893 (Part 1):2016 Tables 5 and 6, read from the
printed page with amendments 1 and 2. Much of what is uneven is allowed if the
earthquake is worked out from the ways the building sways, as frame.py does
wherever it says "exact". It then counts as met.

- Softness of a floor: the push it carries over how far it moves, with the
  columns held at the ground, as firm earth round them does. Brick walls are
  not counted as stiffness. A floor softer than the one above is allowed with the
  exact method and if it, and those below it, move at most 0.2% of their height.
  The design itself does not count on that earth: its columns start at the
  footings. Where that makes the lowest floor less than 70% as stiff
  as the next, beams in the ground are missing, and it is marked "look".
- Strength of a floor: the columns have one size and one set of bars from the
  ground up, so it goes with the sum of b D2 of the columns that reach it, over
  its height. The load on the columns is left out of it, which makes a low floor
  stronger than it looks here, so between 80% and 100% is marked "look".
- Leaning (P-delta): the stability index of IS 456 Annex E-2. Over 0.04 the columns
  count as swaying and frame.py raises the sideways forces by 1 / (1 - Q).
  Over 0.2 that sum is no longer good enough.
- Sliding and falling over: safety 1.5 (IS 1904:2021 Cl. 17.1.1 and 17.1.2),
  with the friction of stand.py for the kind of soil, assumed, and no help from
  the earth beside the footings. Each footing by itself is in stand.py.

Not looked at: floors with large holes, floors that bend in their own plane,
brick walls that make one side stiffer or fill more than a fifth of the plan, and
the building next door, except for the gap to leave to it.
"""

from __future__ import annotations

import math
from typing import Any

import building
import earthquake as quake
import frame
import stand

SAFE = 1.5
TOO_SOFT = 0.2
WAY = {"x": "across the plan", "y": "down the plan"}


def _row(name: str, state: str, text: str, clause: str, do: str = "") -> dict[str, str]:
    return {"name": name, "state": state, "text": text, "clause": clause, "do": do if state != "ok" else ""}


def _floor(level: int) -> str:
    return (["ground", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth"][level - 1] if level <= 10 else f"{level - 1}th") + " floor"


def softness(k: list[float]) -> list[tuple[float, float]]:
    """For every storey but the top one: its stiffness over that of the one above, and over the average of the three above (none above it: the same)."""
    out = []
    for n in range(len(k) - 1):
        three = k[n + 1:n + 4]
        out.append((k[n] / k[n + 1], k[n] * 3 / sum(three) if len(three) == 3 else math.inf))
    return out


def _soft(sway) -> dict[str, str]:
    ways = sway["directions"]
    found = [(one, n + 1, d) for d in "xy" for n, (one, _) in enumerate(softness(ways[d]["stiff"]))]
    name, clause = "No soft floor", "IS 1893 Table 6 (i)"
    if not found:
        return _row(name, "ok", "The building has one floor.", clause)
    low, level, d = min(found)
    text = f"The {_floor(level)} is {100 * low:.0f}% as stiff as the one above, {WAY[d]}."
    deep = min(softness([s["shear"] / max(s["move"], 1e-9) for s in ways[d]["storeys"]])[0][0] for d in "xy")
    if low >= 1 - 1e-9:
        if deep < 0.7:
            return _row(name, "look", f"Above the ground the floors are even. But the columns also run down to the footings with little to hold them there, and with that length the ground floor is only {100 * deep:.0f}% as stiff as the next one.", clause,
                        "Put beams in the ground between all columns, or make the footings less deep.")
        return _row(name, "ok", text, clause)
    moves = max(1000 * s["ratio"] for one in ways.values() for s in one["storeys"][:max(n for q, n, _ in found if q < 1 - 1e-9)])
    text += f" Under 100% is soft. That is allowed if this floor and those below move at most 2 mm for every metre of height; they move {moves:.1f} mm."
    if moves <= 2 + 1e-9 and not sway["exact"]:
        return _row(name, "look", text + " It also needs the more exact earthquake method, which this building did not get.", clause, "An engineer must check that floor.")
    return _row(name, "ok" if moves <= 2 + 1e-9 else "bad", text, clause,
                "Make that floor less high, use bigger columns, or put concrete walls round the lift. Buildings often fail at a soft floor.")


def _weak(r, tall) -> dict[str, str]:
    name, clause, floors = "No weak floor", "IS 1893 Table 6 (vi)", len(tall)
    if floors < 2:
        return _row(name, "ok", "The building has one floor.", clause)
    found = []
    for d, (wide, deep) in (("x", ("D", "b")), ("y", ("b", "D"))):  # D lies along the plan
        have = [sum(c[deep] * c[wide] ** 2 for c in r["columns"] if len(c["storeys"]) > k) / tall[k] for k in range(floors)]
        found += [(have[k] / have[k + 1], k + 1, d) for k in range(floors - 1) if have[k + 1]]
    low, level, d = min(found)
    text = f"The columns of the {_floor(level)} are {100 * low:.0f}% as strong sideways as those above, {WAY[d]}. At least 100% is asked. The weight that columns carry is left out here, and it makes the lower ones stronger."
    return _row(name, "bad" if low < 0.8 - 1e-9 else "look" if low < 1 - 1e-9 else "ok", text, clause, "Make that floor less high. The app gives a column one size from the ground up; an engineer can make it stronger on that floor alone.")


EXACT = " The code then asks for the more exact earthquake method, which was used here."


def _heavy(sway) -> dict[str, str]:
    name, clause, weights = "Floors of like weight", "IS 1893 Table 6 (ii)", sway["weights"]
    found = [(weights[k] / weights[k - 1], k + 1) for k in range(1, len(weights) - 1) if weights[k - 1]]  # the roof is let off
    if not found:
        return _row(name, "ok", "Too few floors for it to matter.", clause)
    most, level = max(found)
    even, text = most <= 1.5 + 1e-9, f"The heaviest step is at the top of the {_floor(level)}: {most:.2f} times the floor below it. Up to 1.5 is even."
    return _row(name, "ok" if even or sway["exact"] else "look", text + ("" if even or not sway["exact"] else EXACT), clause, "Put less weight there, or make the floors more alike.")


def _corners(b, bays) -> dict[str, str]:
    """Inner corners of the plan that go in deeper than 15% both ways."""
    size = (sum(b["xs"]), sum(b["ys"]))
    at = ([sum(b["xs"][:k]) for k in range(len(b["xs"]) + 1)], [sum(b["ys"][:k]) for k in range(len(b["ys"]) + 1)])
    outside = {(i, j) for i in range(-1, len(b["xs"]) + 1) for j in range(-1, len(b["ys"]) + 1)} - bays
    reached, todo = set(), [(-1, -1)]
    while todo:
        one = todo.pop()
        if one in outside and one not in reached:
            reached.add(one)
            todo += [(one[0] + p, one[1] + q) for p, q in ((1, 0), (-1, 0), (0, 1), (0, -1))]
    worst = 0.0
    for i in range(1, len(b["xs"])):
        for j in range(1, len(b["ys"])):
            empty = [(p, q) for p in (0, 1) for q in (0, 1) if (i - 1 + p, j - 1 + q) not in bays]
            if len(empty) != 1 or (i - 1 + empty[0][0], j - 1 + empty[0][1]) not in reached:
                continue
            p, q = empty[0]
            in_x, in_y = (size[0] - at[0][i] if p else at[0][i]) / size[0], (size[1] - at[1][j] if q else at[1][j]) / size[1]
            worst = max(worst, min(in_x, in_y))
    holes = bool(outside - reached)
    text = (f"An inner corner goes in {100 * worst:.0f}% of the plan both ways. Over 15% is uneven." if worst else "The plan has no inner corners.") + (" There is an open yard inside, which is not judged here." if holes else "")
    return _row("Even plan", "look" if worst > 0.15 or holes else "ok", text, "IS 1893 Table 5 (ii)", "Such corners tear in an earthquake, and the code asks for a model whose floors can bend in their own plane, which this app does not make. Fill the corner, or split the building into rectangles with a gap between them.")


def _steps(b, heights, exact) -> dict[str, str]:
    most, where = 1.0, 0
    for k in range(2, int(b["floors"]) + 1):
        for n, gaps in ((0, b["xs"]), (1, b["ys"])):
            wide = [sum(gaps[i] for i in {bay[n] for bay, h in heights.items() if h >= s}) for s in (k - 1, k)]
            if wide[1] and wide[0] / wide[1] > most:
                most, where = wide[0] / wide[1], k
    text = f"The {_floor(where - 1)} is {most:.2f} times as wide as the one above it. Up to 1.25 is even." if where else "All floors are equally wide."
    even = most <= 1.25 + 1e-9
    return _row("Even upwards", "ok" if even or exact else "look", text + ("" if even or not exact else EXACT), "IS 1893 Table 6 (iii)", "The floor at the step takes more of the earthquake. An engineer must check it there.")


def _periods(sway) -> dict[str, str]:
    """The slowest sway each way, by the shape that carries most of the building that way."""
    x, y = (max(sway["directions"][d]["modes"], key=lambda one: one["share"])["period"] for d in "xy")
    apart = abs(x - y) / max(x, y)
    return _row("Different sway each way", "ok" if apart >= 0.1 else "look", f"One sway takes {x:.2f} s across the plan and {y:.2f} s down the plan, {100 * apart:.0f}% apart. In zones IV and V the code asks for at least 10%, so that the two do not feed each other.",
                "IS 1893 Table 6 (vii)", "Turn or stretch some columns so that the building is stiffer one way. Square and even buildings often miss this, so ask an engineer whether it matters here.")


def _lean(sway) -> dict[str, str]:
    q = sway["stability"]
    more = max(sway["leans"].values())
    text = f"Its own weight adds {100 * q / max(1 - q, 0.01):.1f}% when it sways (stability index {q:.3f}). "
    text += "Under 4% may be left out." if more == 1 else f"That is counted: the sideways forces are raised by up to {100 * (more - 1):.0f}%, and the columns are designed as swaying."
    return _row("Leaning under its own weight", "bad" if q > TOO_SOFT else "ok", text, "IS 456 Annex E-2", "The building is too soft sideways. Use bigger columns or deeper beams.")


def _shorter(one) -> dict[str, str]:
    """How the columns shorten, and that the parts are designed for it."""
    text = f"The weight makes the columns up to {one['most']:.1f} mm shorter while the building goes up. Neighbours differ by at most {one['apart']:.1f} mm, at beam {one['beam']} over the {_floor(one['level'])}. "
    return _row("Columns that get shorter", "ok", text + "Beams, columns and footings are designed for what that moves between them.", "IS 456 Cl. 22.4")


def _stands(r, sway, size, deep, mu) -> list[dict[str, str]]:
    heights = [sum(r["tall"][:k + 1]) + deep for k in range(len(r["tall"]))]
    slide, fall = [], []
    for d, n in (("x", 0), ("y", 1)):
        one = sway["directions"][d]
        gust = sway["wind"]["directions"][d]["push"]
        slide.append(mu * one["weight"] / max(sum(one["push"]), sum(gust)))
        middle = one["middle"]
        arm = min(middle, size[n] - middle)
        fall.append(one["weight"] * arm / max(sum(f * h for f, h in zip(p, heights)) for p in (one["push"], gust)))
    piled = bool(r.get("piles"))
    first = _row("Sliding", "ok" if min(slide) >= SAFE or piled else "look", "The piles hold it sideways; they are checked one by one." if piled else
                 f"{min(slide):.1f} times safe with a friction of {mu:g} on the soil (assumed). At least {SAFE:g} is asked.", "IS 1904 Cl. 17.1.1",
                 "Deeper footings or beams in the ground help, because the earth beside them then holds too. That help is not counted here.")
    return [first, _row("Falling over", "ok" if min(fall) >= SAFE else "bad", f"{min(fall):.1f} times safe. At least {SAFE:g} is asked.", "IS 1904 Cl. 17.1.2", "The building is too narrow for its height. Make the plan wider.")]


def look(b: dict[str, Any], r: dict[str, Any], parts: list[dict[str, Any]], heights: dict[tuple[int, int], int]) -> list[dict[str, str]]:
    sway = r["frame"]["sway"]
    ways, size = sway["directions"], (sum(b["xs"]), sum(b["ys"]))
    out = [_soft(sway), _weak(r, r["tall"]), _heavy(sway), _steps(b, heights, sway["exact"]), _corners(b, set(heights))]
    out.append(_row("Twisting", "bad" if sway["twist"] > frame.TWIST_LIMIT else "ok", f"One side moves {sway['twist']:.2f} times as far as the other. At most {frame.TWIST_LIMIT:g} is allowed.", "IS 1893 Table 5 (i), limit of the 2016 edition",
                    "Make the plan or the columns more even."))
    out.append(_row("Sideways movement", "bad" if sway["drift"] > frame.DRIFT_LIMIT else "ok", f"A floor moves at most {1000 * sway['drift']:.1f} mm for every metre of its height. The limit is {1000 * frame.DRIFT_LIMIT:g} mm.", "IS 1893 Cl. 7.11.1",
                    "Use bigger columns or deeper beams."))
    if b["zone"] in ("IV", "V") and sway["exact"]:
        out.append(_periods(sway))
    fck = b.get("fck") or building.FCK
    if b["zone"] != "II" and sum(r["tall"]) > 15:
        out.append(_row("Concrete for a tall building", "ok" if fck >= 25 else "bad", f"It is {sum(r['tall']):.1f} m tall with M{fck:g}. Over 15 m at least M25 is asked in zones III to V.", "IS 13920 Cl. 5.2", "Choose M25 concrete."))
    out.append(_lean(sway))
    out.append(_shorter(r["frame"]["shorten"]))
    if b["zone"] != "II":
        columns = [p for p in parts if p["kind"] == "column"]
        fail = [p["id"] for p in columns if any(f["name"] == "Strong column" for f in p["fails"])]
        out.append(_row("Columns stronger than beams", "bad" if fail else "ok", f"{', '.join(fail[:5])}{' and more' if len(fail) > 5 else ''}: the beams are stronger, so the columns would give way first." if fail else
                        f"At all {len(columns)} columns the beams give way first, which keeps the building standing.", "IS 13920 Cl. 7.2.1", "Use bigger columns there, or smaller beams."))
    out += _stands(r, sway, size, r["footDepth"], stand.friction(b))
    far = max(one["storeys"][-1]["far"] for one in ways.values())
    times = quake.RESPONSE_REDUCTION if b["zone"] != "II" else frame.ORDINARY
    out.append(_row("Gap to a building next door", "ok", f"Leave at least {math.ceil(times * far / 10) * 10:g} mm for this building, and as much again as the other one moves, so that they do not hit each other.", "IS 1893 Cl. 7.11.3"))
    return out


def todo(rows: list[dict[str, str]]) -> dict[str, Any]:
    bad = [x for x in rows if x["state"] != "ok"]
    if not bad:
        return {"name": "Shape and stability of the whole building", "done": True, "text": f"All {len(rows)} checks are met."}
    return {"name": "Shape and stability of the whole building", "done": False, "text": " ".join(f"{x['name']}: {x['text']}" for x in bad[:3]) + (" See the list for the rest." if len(bad) > 3 else "")}
