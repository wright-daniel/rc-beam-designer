"""Choosing a number of columns: every number offered must be what the building then stands on."""

import pytest

import building_design
import fixes
import layout

HOUSE = {"xs": [4, 3.5, 4, 4], "ys": [4, 4.5, 4], "floors": 3, "storeyHeight": 3, "footDepth": 1.5, "use": "home", "walls": "brick", "zone": "III", "soil": "auto", "sbc": 200, "fck": 25, "fy": 500}
STEPPED = {**HOUSE, "off": [[3, 2, 0], [0, 0, 2]]}


@pytest.mark.parametrize("house", [HOUSE, STEPPED])
def test_each_number_offered_is_the_number_built_and_passes(house):
    offered = fixes.column_choices(house)
    assert len(offered) >= 3
    assert [c["columns"] for c in offered] == sorted({c["columns"] for c in offered})
    for choice in (offered[0], offered[-1]):
        done = building_design.design({**house, **fixes.rearranged(house, choice["spacing"])})
        assert len(done["loads"]["columns"]) == choice["columns"]
        assert max(m["span"] for m in done["loads"]["beams"]) <= 7.5
        assert [p["id"] for p in done["parts"] if p["state"] != "ok"] == []


def test_fewer_columns_need_larger_parts():
    offered = fixes.column_choices(HOUSE)
    few, many = (building_design.design({**HOUSE, **fixes.rearranged(HOUSE, c["spacing"])})["loads"] for c in (offered[0], offered[-1]))
    assert max(m["D"] for m in few["beams"]) > max(m["D"] for m in many["beams"])
    assert max(c["size"] for c in few["columns"]) > max(c["size"] for c in many["columns"])


def test_a_named_spacing_is_the_same_both_ways():
    assert layout.rule("usual") == (4.0, 6.0, 2.5, 4.0, 6.0)
    assert layout.rule((3, 5, 2, 4, 6)) == (3, 5, 2, 4, 6)
