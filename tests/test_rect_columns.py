"""Rectangular columns in a building: `sizes["B2"] = [across the plan, down the plan]` in mm."""

import pytest

import building
import building_design as whole
from column_design_rc import design_column

PLAN = {"xs": [4, 3.5], "ys": [4.5, 3.5], "floors": 2, "storeyHeight": 3, "use": "home", "walls": "brick", "zone": "IV", "soil": "auto",
        "soilKind": "gravel", "sbc": 200, "sbcSource": "report"}
MINE = {"B2": [300, 600], "A1": [600, 300], "C2": [300, 450]}


def _turned(name):
    """The name of the same column once the plan is turned: B1 becomes A2."""
    return chr(64 + int(name[1:])) + str(ord(name[0]) - 64)


@pytest.fixture(scope="module")
def pair():
    turned = {**PLAN, "xs": PLAN["ys"], "ys": PLAN["xs"], "sizes": {_turned(k): v[::-1] for k, v in MINE.items()}}
    return whole.design({**PLAN, "sizes": MINE}), whole.design(turned)


def _part(r, name):
    return next(p for p in r["parts"] if p["id"] == name)


def test_one_number_is_a_square():
    loads = lambda size: building.loads({**PLAN, "sizes": {"B2": size}})  # noqa: E731
    assert loads([450]) == loads([450, 450])


def test_the_sides_point_the_right_way(pair):
    a = pair[0]
    c = next(c for c in a["loads"]["columns"] if c["id"] == "B2")
    assert (c["b"], c["D"]) == (300, 600)
    p, foot = _part(a, "B2"), _part(a, "B2/f")
    assert p["size"] == "300 × 600 mm"
    # Beams across the plan bend the column along its 300 mm side, which is the depth D of the design page.
    assert (p["send"]["D"], p["send"]["b"]) == (300, 600)
    assert (foot["send"]["colD"], foot["send"]["colB"]) == (300, 600)


def test_a_turned_plan_gives_turned_forces(pair):
    one, two = (r["loads"]["frame"]["columns"] for r in pair)
    other = lambda k: k.translate(str.maketrans("xyXY", "yxYX")) if k != "eqAxial" else k  # noqa: E731
    swap = {"xDead": "yDead", "xLive": "yLive", "yDead": "xDead", "yLive": "xLive"}
    for name, storeys in one.items():
        for a, b in zip(storeys, two[_turned(name)]):
            for k in ("dead", "live", *swap, "eqX", "eqY", "baseX", "baseY", "eqXWith", "eqYWith"):
                key = swap.get(k) or (other(k) if k.startswith(("eq", "base")) else k)
                assert a[k] == pytest.approx(b[key], abs=0.02), (name, k)
    assert pair[0]["loads"]["cost"] == pytest.approx(pair[1]["loads"]["cost"], rel=0.02)


def test_the_longer_side_draws_the_push():
    """A column is stiffer along its longer side, so it takes more of the bending there."""
    eq = lambda size: whole.design({**PLAN, "sizes": {"B2": size}})["loads"]["frame"]["columns"]["B2"][0]  # noqa: E731
    wide, deep = eq([600, 300]), eq([300, 600])
    assert wide["eqX"] > 1.5 * deep["eqX"] and deep["eqY"] > 1.5 * wide["eqY"]


def test_a_thin_column_does_not_pass_unseen():
    """IS 13920 Cl. 7.1: at least 300 mm, and not thinner than 0.4 of the longer (Amendment 1) side."""
    r = whole.design({**PLAN, "sizes": {"B2": [300, 800]}})
    p = _part(r, "B2")
    assert p["state"] != "ok" and "'required': 0.4" in p["reason"] + str(p["fails"])
    assert _part(whole.design({**PLAN, "sizes": {"B2": [230, 450]}}), "B2")["state"] != "ok"


@pytest.mark.parametrize("extra", [{"foot": "raft"}, {"foot": "pile"}, {"edges": [0, 0, None, None]}])
def test_every_foundation_takes_them(extra):
    r = whole.design({**PLAN, "sizes": MINE, **extra})
    assert all(p["verdict"] in ("SAFE", "UNSAFE", "DETAILING REQUIRED") for p in r["parts"])
    assert r["loads"]["quantities"] and not any(p["kind"] == "column" and p["state"] == "fail" for p in r["parts"])


def test_concrete_follows_the_two_sides():
    volume = lambda size: next(k["concrete"] for k in whole.design({**PLAN, "sizes": {"B2": size}})["loads"]["quantities"]["kinds"] if k["kind"] == "column")  # noqa: E731
    # The columns stand on their footings, and those are 50 mm thicker here and there when the column is turned.
    assert volume([300, 600]) == pytest.approx(volume([600, 300]), rel=3e-3)
    assert volume([600, 600]) > volume([300, 600])


def test_each_way_has_its_own_beams():
    """The strong-column check compares each side with the beams that bend the column along it."""
    form = {"shape": "rect", "b": 300, "D": 600, "height": 3, "ends": "fixed", "cover": 40, "fck": 25, "fy": 500, "pDead": 500, "pLive": 150, "ductile": True, "beamStrength": 250,
            "earthquake": {"mode": "given", "axial": 50, "mx": 100, "my": 30, "both": True}, "fixed": {"dia": 20, "nx": 3, "ny": 3}}
    both = design_column(form)
    own = design_column({**form, "beamStrengthX": 250, "beamStrengthY": 100})
    assert own["strongColumn"]["ratio"] > both["strongColumn"]["ratio"]
    assert design_column({**form, "beamStrengthX": 250, "beamStrengthY": 250})["strongColumn"] == both["strongColumn"]


def test_a_size_must_be_in_range():
    assert building.validate({**PLAN, "sizes": {"B2": [300, 5000]}}) and not building.validate({**PLAN, "sizes": MINE})
