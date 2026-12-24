"""One slab on piles, checked by hand, and the foundation that always gets an answer."""

import math

import pytest

import building_design
import fixes
import pile_raft
import piles
import raft

CLAY = {"type": "clay", "cu": 35.0, "alpha": 0.5}


def _slab(p=1500, eq=0.0, xs=(0, 3, 6, 9), ys=(0, 3, 6)):
    columns = [{"id": f"{i}{j}", "at": [i, j], "colB": 450, "colD": 450, "colBarDia": 20, "colBars": 8, "colFck": 25, "pDead": p, "pLive": p / 4,
                **dict.fromkeys(("xDead", "xLive", "yDead", "yLive", "hxDead", "hxLive", "hyDead", "hyLive"), 0.0),
                "eqAxial": eq, "eqX": eq / 4, "eqY": eq / 4, "hxEq": eq / 10, "hyEq": eq / 10} for i in range(len(xs)) for j in range(len(ys))]
    rooms = [[i, j] for i in range(len(xs) - 1) for j in range(len(ys) - 1)]
    return {"fck": 25, "fy": 500, "cover": 85, "sbc": 100, "depth": 1.5, "water": None, "columns": columns, "xs": list(xs), "ys": list(ys), "rooms": rooms, "limits": [None] * 4}


def test_piles_stay_apart_and_inside_an_l_shape():
    shape = raft.outline({"xs": [0, 4, 8], "ys": [0, 4, 8], "rooms": [(0, 0), (0, 1), (1, 1)]}, 0.5)
    at = pile_raft.grid(shape, 1.5, 0.4)
    assert min(math.dist(p, q) for n, p in enumerate(at) for q in at[:n]) >= 1.5 - 1e-6
    for x, y in at:
        assert all(raft._covered(shape, x + a * 0.4, y + b * 0.4) for a in (-1, 1) for b in (-1, 1))
    assert not any(x > 5 and y < 3 for x, y in at)  # the open corner
    assert any(x > 7 for x, _ in at) and any(y < 0.1 for _, y in at)


def test_each_pile_takes_its_share_by_hand():
    s = pile_raft._section([(0.0, 0.0), (2.0, 0.0), (4.0, 0.0), (0.0, 3.0), (2.0, 3.0), (4.0, 3.0)])
    cols = [{"place": (3.0, 1.5)}]
    case = {"name": "", "p": [600.0], "mx": [0.0], "my": [0.0], "push": [30.0, 0.0]}
    # 600 / 6, and (600 x 1 m + 30 kN over 1 m) x 2 / (4 x 2^2) for the piles at the ends.
    one = pile_raft._loads(cols, [case], s, 1.0, 5.0)[0]
    assert one["r"] == pytest.approx([105 - 78.75, 105, 105 + 78.75] * 2)
    assert one["push"] == pytest.approx(5)


def test_a_strip_balances_over_its_piles():
    i = _slab()
    cols = [{**c, "place": (i["xs"][c["at"][0]], i["ys"][c["at"][1]])} for c in i["columns"]]
    g = raft._ground(i, cols, 0.5, lambda shape: pile_raft._section(pile_raft.grid(shape, 1.5, 0.4)))
    strip = next(x for x in raft._strips(i, cols, g["shape"]) if x["way"] == 0)
    last = raft._forces(strip, cols, g["strength"], g["section"])[-1]
    assert last["shear"] < 1 and max(last["bottom"], last["top"]) < 5  # kN/m and kN.m/m, beside hundreds under the columns
    assert sum(len(x) for x in raft._hold(g["section"], strip)) > 0


def test_the_slab_passes_every_check_and_carries_the_building():
    i = _slab(600, eq=80)
    r = pile_raft.design(i, CLAY)
    assert r["verdict"] == "SAFE", r["verdictReason"]
    total = sum(1.25 * c["pDead"] for c in i["columns"])
    assert len(r["piles"]) * r["safe"] >= total
    assert {"load", "block", "sideways", "pileBending", "punchingPile", "punching", "bottomX", "topY"} <= set(r["checks"])
    assert "soilPressure" not in r["checks"]


def test_a_test_load_from_the_soil_report_is_used():
    r = pile_raft.design(_slab(), CLAY, 500, 18, 700.0)
    assert (r["dia"], r["length"], r["safe"]) == (500, 18, 700.0)


def _uneven(**also):
    """Columns only 1.3 to 2.5 m apart on lines that do not line up, 6 floors high."""
    gone = [[*at, 6] for at in ([1, 0], [3, 0], [0, 1], [2, 1], [4, 1], [1, 2], [3, 2], [2, 3], [0, 3], [4, 3])]
    return {"xs": [2, 1.5, 2.5, 2], "ys": [1.5, 2.5, 2, 2], "off": [], "goneColumns": gone, "floors": 6, "storeyHeight": 3, "use": "home", "walls": "brick", "inner": "usual", "zone": "III",
            "soil": "medium", "soilKind": "clay", "sbc": 100, "sbcSource": "own", "fck": 25, "fy": 500, "footDepth": 1.5, **also}


def test_caps_that_touch_become_one_slab_on_piles():
    d = building_design.design(_uneven(foot="pile"))
    slab = next(p for p in d["parts"] if p.get("shape"))
    assert d["loads"]["raft"] == "piles" and d["loads"]["piles"]["slab"] and not d["loads"]["clashes"]
    assert slab["state"] == "ok" and len(slab["piles"]) == d["loads"]["piles"]["count"]
    kinds = {k["kind"]: k for k in d["loads"]["quantities"]["kinds"]}
    one = d["loads"]["piles"]
    assert kinds["pile"]["concrete"] == pytest.approx(one["count"] * piles.volume(one["dia"], one["length"]))


def test_an_estimate_never_passes_and_says_what_to_prove():
    d = building_design.design(_uneven(foot="aim", sbc=50))
    feet = [p for p in d["parts"] if p["kind"] == "footing"]
    one = d["loads"]["piles"]
    assert feet and all(p["state"] == "check" and p["estimate"] and str(one["aim"]) in p["reason"] for p in feet)
    assert one["aim"] > one["known"] and max(p["pile"]["most"] for p in feet) <= one["aim"]
    assert any("test-load" in t["text"] and not t["done"] for t in d["todo"])


def test_the_search_always_ends_with_an_answer():
    found = fixes.fixes(_uneven(sbc=50))
    best = found["plan"]
    assert best and best["left"] == 0
    assert not best["estimate"] or "pile test" in best["estimate"]
    assert any("engineer" in t for t in best["open"])
