"""Every load says where it comes from, and the sources add up to it."""

import pytest

import building

BASE = dict(xs=[4, 3.5, 4], ys=[4, 4.5], off=[], floors=3, storeyHeight=3, use="home", walls="brick", zone="IV", soil="medium", sbc=150)
CASES = {
    "house": {},
    "everything": dict(off=[[2, 1, 2]], stairs=[[0, 0, 1, "dog", "top", 0, 0, 0], [0, 0, 2, "dog", "top", 0, 0, 0]], lifts=[[1, 0, "bottom", 0, 6]], tanks=[[2, 0, 1000, "plastic"]],
                       splits=[[0, 1, 1, "x", 0.5]], balconies=[["x", 0, 2, 2, 1.2]]),
}


@pytest.mark.parametrize("name", CASES)
def test_sources_add_up(name):
    b = {**BASE, **CASES[name]}
    assert not building.validate(b)
    r = building.loads(b)
    for m in r["beams"]:
        for row in m["levels"]:
            assert sum(s[2] for s in row["src"]) == pytest.approx(row["dead"]) and sum(s[3] for s in row["src"]) == pytest.approx(row["live"])
    for c in r["columns"]:
        got = 0.0
        for s in reversed(c["storeys"]):
            got += sum(x[2] for x in s["src"])
            assert got == pytest.approx(s["dead"])
