"""The frame analysis against textbook answers and against equilibrium."""

import pytest

import building
import building_design
import frame

BASE = dict(xs=[4, 3.5, 4], ys=[4, 4.5], off=[], floors=3, storeyHeight=3, use="home", walls="brick", zone="IV", soil="medium", sbc=150)


def run(**more):
    b = {**BASE, **more}
    assert not building.validate(b)
    r = building.loads(b)
    return b, r, frame.analyse(b, r)


def spans(n, L=6.0, ei=1.0):
    return [{"L": L, "ei": ei, "from": k, "to": k + 1} for k in range(n)]


def test_continuous_beam_on_thin_columns():
    w, L = 10.0, 6.0
    got = frame.floor_line([1e-9] * 3, spans(2), [(0, w, []), (1, w, [])])
    middle = sum(rows[0][1] for _, rows in got)
    assert middle == pytest.approx(w * L * L / 8)
    assert sum(rows[0][0] for _, rows in got) == pytest.approx(0, abs=1e-6)
    # One span loaded: wL²/16 over the middle support.
    assert got[0][1][0][1] == pytest.approx(w * L * L / 16)
    assert got[0][1][1][0] == pytest.approx(w * L * L / 16)


def test_beam_between_very_stiff_columns():
    w, L = 10.0, 6.0
    (_, rows), (_, point) = frame.floor_line([1e9] * 2, spans(1), [(0, w, []), (0, 0.0, [(30.0, 2.0)])])
    assert rows[0] == pytest.approx((w * L * L / 12,) * 2)
    assert point[0] == pytest.approx((30 * 2 * 16 / 36, 30 * 4 * 4 / 36))


def test_loose_end_of_a_beam():
    (_, rows), = frame.floor_line([1e9, None], spans(1), [(0, 10.0, [])])
    assert rows[0] == pytest.approx((10 * 36 / 8, 0.0))


def test_portal_frame_pushed_sideways():
    """Fixed feet: base Hh/4 (3k + 1) / (6k + 1) x 2, top Hh/2 3k / (6k + 1), k = (Ib/L) / (Ic/h)."""
    ic, ib, h, L, push = 1000.0, 1500.0, 3.0, 5.0, 40.0
    line = frame.Line({("A", 1): (ic, 1e12, h), ("B", 1): (ic, 1e12, h)}, [("AB", 1, "A", "B", L, ib)])
    got = line.forces([push / line.stiff[0][0]])
    k = (ib / L) / (ic / h)
    foot, head = push * h / 2 * (3 * k + 1) / (6 * k + 1), push * h / 2 * 3 * k / (6 * k + 1)
    for c in "AB":
        assert abs(got["columns"][(c, 1)]["bottom"]) == pytest.approx(foot, rel=1e-5)
        assert abs(got["columns"][(c, 1)]["top"]) == pytest.approx(head, rel=1e-5)
    left, right = got["beams"][("AB", 1)]
    assert abs(left) == pytest.approx(head, rel=1e-5) and left == pytest.approx(-right, rel=1e-5)


def test_tall_frame_is_in_balance():
    h, L = 3.2, 5.0
    columns = {(c, k): (9000.0 + 500 * c, 2e6, h) for c in range(4) for k in range(1, 6)}
    line = frame.Line(columns, [(f"{c}", k, c, c + 1, L, 7000.0) for c in range(3) for k in range(1, 6)])
    push = [5.0, 10.0, 20.0, 30.0, 45.0]
    moved = [sum(f * m[line.at[k]] for f, m in zip(push, line.moves)) for k in range(1, 6)]
    got = line.forces(moved)
    assert got["push"] == pytest.approx(push)
    for k in range(1, 6):  # what is pushed above a storey goes through its columns
        shear = sum(-(got["columns"][(c, k)]["top"] + got["columns"][(c, k)]["bottom"]) / h for c in range(4))
        assert shear == pytest.approx(sum(push[k - 1:]))
    turning = sum(f * h * k for k, f in enumerate(push, 1))
    held = sum(got["columns"][(c, 1)]["axial"] * c * L - got["columns"][(c, 1)]["bottom"] for c in range(4))
    assert abs(held) == pytest.approx(turning)


def test_every_joint_is_in_balance():
    """At a joint the beams' moments and the columns' moments add up to nothing."""
    joints = [300.0, 500.0, 200.0]
    for turns, rows in frame.floor_line(joints, [{"L": 4.0, "ei": 900.0, "from": 0, "to": 1}, {"L": 6.0, "ei": 1500.0, "from": 1, "to": 2}],
                                        [(0, 12.0, [(20.0, 1.0)]), (1, 9.0, [])]):
        assert rows[0][0] == pytest.approx(joints[0] * turns[0])
        assert rows[1][0] - rows[0][1] == pytest.approx(joints[1] * turns[1])
        assert -rows[1][1] == pytest.approx(joints[2] * turns[2])


def test_the_load_is_all_carried():
    whole = lambda k, r, f: (sum(s[0][k] - max(s[0]["moved"][k], 0) for s in f["columns"].values()), sum(c["storeys"][0][k] for c in r["columns"]))  # noqa: E731
    _, r, f = run(splits=[[0, 0, 2, "x", 0.4]])
    _, r2, f2 = run(goneColumns=[[1, 1, 1]])
    for k in ("dead", "live"):
        got, want = whole(k, r, f)
        assert got == pytest.approx(want, rel=1e-6)
        # The long beam carries half of the beams that rest on it, though their stiff ends take a little more: never less in total.
        got, want = whole(k, r2, f2)
        assert want <= got < 1.03 * want


def test_a_symmetric_building_gives_symmetric_forces():
    _, r, f = run(xs=[4, 4], ys=[4, 4])
    corners = [f["columns"][k][0] for k in ("A1", "A3", "C1", "C3")]
    for k in corners[0]:
        assert all(c[k] == pytest.approx(corners[0][k], rel=1e-6) for c in corners)
    assert f["sway"]["directions"]["x"]["offCentre"] == pytest.approx(0, abs=1e-9)


def test_the_earthquake_force_reaches_the_ground():
    b, r, f = run()
    way = f["sway"]["directions"]["x"]
    assert way["base"] == pytest.approx(way["share"] * way["weight"]) == pytest.approx(sum(way["push"]))
    assert way["weight"] == pytest.approx(r["earthquake"]["weight"])
    # The columns of the ground storey, down to the plinth beams, resist the whole push with the moments at their two ends.
    assert sum(2 * s[0]["eqX"] for s in f["columns"].values()) / r["tall"][0] >= way["base"]


def test_an_uneven_building_twists():
    _, _, even = run(xs=[4, 4], ys=[4, 4])
    _, _, corner = run(xs=[4, 4], ys=[4, 4], sizes={"A1": [700], "A2": [700], "A3": [700]})
    assert corner["sway"]["twist"] > even["sway"]["twist"]
    assert corner["sway"]["directions"]["y"]["offCentre"] > 1


def test_deeper_footings_move_more():
    assert run(footDepth=3)[2]["sway"]["drift"] > run()[2]["sway"]["drift"]


def test_single_span_envelope_by_hand():
    """A beam on its own: dead and live moments at the faces of its columns."""
    m = {"span": 5.0, "from": (0, 0), "to": (1, 0)}
    s = {"dead": (20.0, 20.0), "live": [(10.0, 10.0)], "own": 0, "wd": 12.0, "pd": [], "wl": 6.0, "pl": []}
    side = {(0, 0): (0.4, 0.4), (1, 0): (0.4, 0.4)}
    got = frame._envelope(m, s, (0.0, 0.0), side, 0.0)
    at = lambda w, end, x: w * x * (5 - x) / 2 - end  # noqa: E731
    assert got["gravitySagging"] == pytest.approx(1.5 * (at(12, 20, 2.5) + at(6, 10, 2.5)))
    assert got["gravityHogging"] == pytest.approx(-1.5 * (at(12, 20, 0.2) + at(6, 10, 0.2)))
    assert got["gravityShear"] == pytest.approx(1.5 * 18 * 2.3)
    shaken = frame._envelope(m, s, (50.0, 50.0), side, 0.0)
    # 1.5 (DL + EL) at the face, where the sway moment is 50 x (1 - 2 x 0.04)
    assert shaken["hogging"] == pytest.approx(max(-1.5 * at(12, 20, 0.2) + 1.5 * 46, -1.2 * (at(12, 20, 0.2) + at(6, 10, 0.2)) + 1.2 * 46))
    assert shaken["shear"] == pytest.approx(max(1.5 * 12 * 2.3 + 1.5 * 20, 1.2 * 18 * 2.3 + 1.2 * 20))


@pytest.mark.parametrize("more", [{}, {"zone": "II"}, {"zone": "V", "floors": 4}, {"goneColumns": [[1, 1, 1]]}, {"off": [[2, 1]], "footDepth": 2.5}])
def test_every_part_is_designed_with_the_frame_forces(more):
    d = building_design.design({**BASE, **more})
    assert [p["id"] for p in d["parts"] if p["state"] != "ok"] == []
    beam = next(p for p in d["parts"] if p["kind"] == "beam")
    assert beam["send"]["moments"] == "frame" and beam["send"]["frMe"] > 0
    column = next(p for p in d["parts"] if p["kind"] == "column")
    assert column["send"]["eqMode"] == "given" and column["send"]["eqMx"] > 0
    assert next(t for t in d["todo"] if t["name"].startswith("Frame"))["done"]


def test_deep_footings_and_open_ground_floor_still_give_answers():
    d = building_design.design({**BASE, "footDepth": 5, "heights": [[1, 4.5]]})
    assert all(p["reason"] or p["bars"] for p in d["parts"])
    assert all(p["fails"] or p["state"] == "ok" for p in d["parts"])


def test_the_top_storey_is_looked_at_too():
    """Little load and much bending at the top can need more steel than the foot of the column."""
    b = {**BASE, "xs": [6, 6], "ys": [6, 6], "floors": 2, "zone": "II"}
    r = building_design._building_loads(b)
    corner = next(c for c in r["columns"] if c["id"] == "A1")
    forms = building_design._column_forms(b, r, corner)
    assert [f["storey"] for f in forms] == [1, 2]
    assert forms[0]["height"] == forms[1]["height"]  # plinth beams hold the lowest one at the ground both ways
    bare = building_design._building_loads({**b, "ties": "own"})
    free = building_design._column_forms(b, bare, next(c for c in bare["columns"] if c["id"] == "A1"))
    assert free[0]["height"] == pytest.approx(forms[0]["height"] + bare["footDepth"])
    assert all(f["eqOrdinary"] == "yes" for f in forms)


def test_a_beam_takes_moments_from_outside():
    from service.beam_service import InputError, design_response

    beam = {"b": 230, "D": 450, "cover": 30, "mainBarDia": 16, "fck": 25, "fy": 500, "span": 4.0, "supportType": "continuous", "supportWidth": 300, "ductile": True}
    forces = {"sagging": 40, "hogging": 85, "shear": 90, "gravitySagging": 35, "gravityHogging": 45, "gravityShear": 70, "reach": 1.0, "me": 30}
    out = design_response({**beam, "loads": {"dead": 15, "live": 5, "selfWeight": True, "analysis": forces}})
    lo = out["result"]["loads"]
    assert (lo["muSagging"], lo["muHogging"], lo["vu"], lo["earthquake"]["me"]) == (40, 85, 90, 30)
    assert out["result"]["supportSection"]["providedSection"]["muR"] >= 85
    assert out["steps"]
    with pytest.raises(InputError):
        design_response({**beam, "supportType": "simply_supported", "ductile": False, "loads": {"dead": 15, "live": 5, "analysis": forces}})


def test_a_short_beam_with_hardly_any_moment_does_not_fail_deflection():
    """The curve of IS 456 Fig. 4 has no value for very low stress; the factor is then 2, not a negative number."""
    from service.beam_service import run_design

    _, r = run_design({"b": 600, "D": 650, "cover": 30, "mainBarDia": 16, "fck": 25, "fy": 500, "span": 3.0, "supportType": "simply_supported", "mu": 2.0, "vu": 10.0})
    assert r["checks"]["deflection"]["status"] == "SAFE"
    assert r["checks"]["deflection"]["breakdown"]["modificationFactorTension"] == 2


def test_the_ground_shakes_up_and_down_too():
    """IS 1893:2016 Cl. 6.4.6 and 6.3.4.1: 0.3 of the upright push joins the sideways one."""
    m = {"span": 5.0, "from": (0, 0), "to": (1, 0)}
    s = {"dead": (0.0, 0.0), "live": [(0.0, 0.0)], "own": 0, "wd": 12.0, "pd": [], "wl": 0.0, "pl": []}
    side = {(0, 0): (0.4, 0.4), (1, 0): (0.4, 0.4)}
    still, shaken = (frame._envelope(m, s, (50.0, 50.0), side, j) for j in (0.0, 0.1))
    assert shaken["shear"] == pytest.approx(still["shear"] + 1.5 * 0.1 * 12 * 2.3)
