"""What stands on the edge of a balcony, or of a room that sticks out, reaches the design of its slab."""

import pytest

import building
import building_design as D
import slab_panel

HOUSE = {"xs": [4, 4], "ys": [4, 4], "floors": 3, "storeyHeight": 3, "footDepth": 1.5, "use": "home", "walls": "brick", "zone": "IV", "soil": "medium",
         "soilKind": "gravel", "sbc": 200, "sbcSource": "report"}


def _slab(**more):
    return next(p for p in D.design({**HOUSE, **more})["parts"] if p["id"].endswith("/b") and p["send"]["type"] == "cantilever")


def test_the_railing_is_designed_for():
    p = _slab(balconies=[["x", 0, 0, 2, 1.2]])
    assert p["send"]["edgeLoad"] == pytest.approx(building.RAILING)
    assert p["send"]["shake"] > 0


def test_the_wall_of_a_room_that_sticks_out_is_designed_for():
    p = _slab(bumps=[["x", 0, 0, 2, 1.0]])
    assert p["send"]["edgeLoad"] > 10  # a brick wall almost 3 m high


def test_more_on_the_edge_needs_more_steel():
    send = _slab(bumps=[["x", 0, 0, 2, 1.0]])["send"]
    with_wall, bare = (D.request("slab", {**send, "edgeLoad": edge}) for edge in (send["edgeLoad"], 0))
    assert with_wall["edgeLoad"] == send["edgeLoad"] and with_wall["shake"] == send["shake"]
    got = [max(s["astRequired"] for s in slab_panel.design_slab_panel(i)["strips"]) for i in (with_wall, bare)]
    assert got[0] > got[1]
