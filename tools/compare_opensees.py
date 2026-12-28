"""
Compare the building analysis (frame.py, shaking.py) with OpenSees, the open
program for earthquake engineering made at the University of California, Berkeley.

OpenSees gets the same building: the same sizes, stiffness, loads and weights. It
then solves it by itself as one frame in space, where frame.py works with a
plane frame for every line of columns and one floor at a time for the loads.

Not needed to run the app or its tests. To run it again:

    pip install openseespy
    PYTHONPATH=. python tools/compare_opensees.py

It writes tests/data/opensees.json, which tests/test_against_opensees.py reads.
"""

import json
import math
import multiprocessing
import pathlib

import openseespy.opensees as ops

import building
import building_design
import earthquake as quake
import frame

HOME = dict(storeyHeight=3, use="home", walls="brick", soil="medium", sbc=200, off=[])
BUILDINGS = {
    "Regular, 4 floors, zone IV": {**HOME, "xs": [4, 4, 4], "ys": [4, 4], "floors": 4, "zone": "IV"},
    "Uneven spans, 5 floors, zone V": {**HOME, "xs": [5, 3, 4.5], "ys": [4.5, 3.5], "floors": 5, "zone": "V", "soil": "soft"},
    "L shape, 3 floors, zone III": {**HOME, "xs": [4, 4.5, 4], "ys": [4, 4, 3.5], "floors": 3, "zone": "III", "off": [[2, 1], [2, 2]]},
    "Columns 230 x 450 and 600 x 300, tall ground floor, zone IV": {**HOME, "xs": [4, 5], "ys": [4, 4.5], "floors": 4, "zone": "IV", "heights": [[1, 4.2]],
                                                                   "sizes": {"A1": [230, 450], "B1": [230, 450], "C1": [230, 450], "A3": [600, 300]}},
    "Hard soil, 8 floors, zone III": {**HOME, "xs": [5, 5, 5], "ys": [5, 4], "floors": 8, "zone": "III", "soil": "hard"},
    "Upper floors set back, 5 floors, zone IV": {**HOME, "xs": [4, 4, 4], "ys": [4, 4], "floors": 5, "zone": "IV", "off": [[2, 0, 2], [2, 1, 2]]},
    "U shape, 3 floors, zone V": {**HOME, "xs": [4, 3.5, 4], "ys": [4, 4, 4], "floors": 3, "zone": "V", "off": [[1, 1], [1, 2]]},
    "Offices with long spans, 4 floors, zone III": {**HOME, "xs": [6, 6], "ys": [6, 5], "floors": 4, "zone": "III", "use": "office"},
    "House, 2 floors, zone III": {**HOME, "xs": [3.5, 4], "ys": [3, 4.5], "floors": 2, "zone": "III"},
    "Light walls, 10 floors, zone III": {**HOME, "xs": [4.5, 4.5, 4.5], "ys": [4.5, 4.5, 4.5], "floors": 10, "zone": "III", "walls": "block"},
    "Every storey its own height, soft soil, zone IV": {**HOME, "xs": [4, 4.5], "ys": [4, 4], "floors": 4, "zone": "IV", "soil": "soft", "heights": [[1, 4], [2, 3.4], [4, 2.8]]},
    "L shape in the mildest zone, 3 floors, zone II": {**HOME, "xs": [4.5, 5, 4], "ys": [4.5, 4, 5], "floors": 3, "zone": "II", "off": [[2, 1], [2, 2]]},
}
FACES = 1e-4  # torsion of the beams and columns is left out in frame.py, so it is next to nothing here


class Model:
    """The building in OpenSees. Joints: (i, j, level); level -1 is the footing, 0 the plinth beam."""

    def __init__(self, b, r, cracked: bool, stiff_columns: bool = False, upto: int = 99, held: int = 0):
        """upto: only the floors that stand when that floor is made. held: 1 if the floors cannot move sideways."""
        self.b, self.r, self.held = b, r, held
        self.e = 5000 * math.sqrt(b.get("fck") or 25) * 1000
        self.x = [sum(b["xs"][:i]) for i in range(len(b["xs"]) + 1)]
        self.y = [sum(b["ys"][:j]) for j in range(len(b["ys"]) + 1)]
        self.z = [0.0]
        for h in r["tall"]:
            self.z.append(self.z[-1] + h)
        self.cols = {tuple(c["at"]): c for c in r["columns"]}
        self.top = {at: len(c["storeys"]) for at, c in self.cols.items()}
        self.top = {at: min(n, upto) for at, n in self.top.items()}
        self.floors = max(self.top.values())
        self.beams = [m for m in r["beams"] if "from" in m and not m.get("slant")]
        self.plinths = [t for t in r["ties"] if t["kind"] == "plinth"]
        assert len(self.beams) == len([m for m in r["beams"]]), "only straight beams from column to column"
        bend, stand = (frame.BEAM_CRACKED, frame.COLUMN_CRACKED) if cracked else (1.0, 1.0)
        ops.wipe()
        ops.model("basic", "-ndm", 3, "-ndf", 6)
        self.node, self.part = {}, {}
        at_ground = {tuple(t[end]) for t in self.plinths for end in ("from", "to")}
        for at, n in self.top.items():
            for k in [-1, *([0] if at in at_ground else []), *range(1, n + 1)]:
                self.node[(*at, k)] = len(self.node) + 1
                ops.node(self.node[(*at, k)], self.x[at[0]], self.y[at[1]], self.z[k] if k >= 0 else -r["footDepth"])
            ops.fix(self.node[(*at, -1)], 1, 1, 1, 1, 1, 1)
        ops.geomTransf("Linear", 1, 0.0, 1.0, 0.0)  # columns: local z along the plan's y, so Iz bends along x
        ops.geomTransf("Linear", 2, 0.0, 0.0, 1.0)  # beams: local z up, so Iy bends up and down
        for at, c in self.cols.items():
            across, down = c["b"] / 1000, c["D"] / 1000
            levels = sorted(k for i, j, k in self.node if (i, j) == at)
            area = across * down * (1e4 if stiff_columns else 1)
            for low, high in zip(levels, levels[1:]):
                self._add(("column", at, max(high, 0)), self.node[(*at, low)], self.node[(*at, high)], area,
                          stand * down * across ** 3 / 12, stand * across * down ** 3 / 12, 1)
        for m in self.beams:
            for load in m["levels"]:
                k = load["level"]
                if k > upto:
                    continue
                self._add(("beam", m["id"], k), self.node[(*m["from"], k)], self.node[(*m["to"], k)], 1.0, bend, None, 2, m)
        for t in self.plinths:
            self._add(("beam", t["id"], 0), self.node[(*t["from"], 0)], self.node[(*t["to"], 0)], 1000.0, bend, None, 2, t)
        self._weights()

    def _add(self, key, one, two, area, i_first, i_second, way, beam=None):
        tag = self.part[key] = len(self.part) + 1
        if beam:  # Iy up and down; the sideways one does not matter, the slab is stiff
            up = i_first * beam["b"] * beam["D"] ** 3 / 12 / 1e12
            ops.element("elasticBeamColumn", tag, one, two, area, self.e, self.e, FACES * up, up, FACES * up, way)
        else:  # local x up, local z along y: Iz for moves along x, Iy for moves along y
            ops.element("elasticBeamColumn", tag, one, two, area, self.e, self.e, FACES * i_first, i_second, i_first, way)

    def _weights(self):
        """The weight that counts in an earthquake stands on the columns; every floor is stiff in its own plane."""
        self.weight, self.centre, self.master = [], [], []
        for k in range(1, self.floors + 1):
            rows = []
            for at, c in self.cols.items():
                if self.top[at] >= k:
                    s = [*c["storeys"], {"dead": 0.0, "counted": 0.0}]
                    rows.append((at, sum(s[k - 1][n] - s[k][n] for n in ("dead", "counted"))))
            total = sum(w for _, w in rows)
            cx, cy = sum(w * self.x[at[0]] for at, w in rows) / total, sum(w * self.y[at[1]] for at, w in rows) / total
            turn = sum(w * ((self.x[at[0]] - cx) ** 2 + (self.y[at[1]] - cy) ** 2) for at, w in rows)
            tag = 100000 + k
            ops.node(tag, cx, cy, self.z[k])
            ops.fix(tag, self.held, self.held, 1, 1, 1, self.held)
            ops.mass(tag, total / 9.81, total / 9.81, 0.0, 0.0, 0.0, turn / 9.81)
            ops.rigidDiaphragm(3, tag, *(self.node[(*at, k)] for at, _ in rows))
            self.weight.append(total)
            self.centre.append((cx, cy))
            self.master.append(tag)

    def solve(self, floors=None, spans=(), joints=()):
        """floors: (along x, along y, turning) on the centre of every floor. spans: (part, even load, point loads). Gives moments and movements."""
        ops.timeSeries("Linear", 1)
        ops.pattern("Plain", 1, 1)
        for tag, (fx, fy, m) in zip(self.master, floors or []):
            ops.load(tag, fx, fy, 0.0, 0.0, 0.0, m)
        for key, w in joints:
            ops.load(self.node[key], 0.0, 0.0, -w, 0.0, 0.0, 0.0)
        for key, even, points, long in spans:
            ops.eleLoad("-ele", self.part[key], "-type", "-beamUniform", 0.0, -even)
            for p, at in points:
                ops.eleLoad("-ele", self.part[key], "-type", "-beamPoint", 0.0, -p, at / long)
        ops.constraints("Transformation")
        ops.numberer("RCM")
        ops.system("BandGeneral")
        ops.integrator("LoadControl", 1.0)
        ops.algorithm("Linear")
        ops.analysis("Static")
        assert ops.analyze(1) == 0
        moves = {key: ops.nodeDisp(tag) for key, tag in self.node.items()}
        forces = {key: ops.eleResponse(tag, "localForce") for key, tag in self.part.items()}
        ops.remove("loadPattern", 1)
        ops.remove("timeSeries", 1)
        ops.reset()
        ops.wipeAnalysis()
        return moves, forces

    def modes(self, count):
        values = ops.eigen("-fullGenLapack", count)
        return [(2 * math.pi / math.sqrt(v), [[ops.nodeEigenvector(t, n + 1, d) for d in (1, 2, 6)] for t in self.master]) for n, v in enumerate(values)]


def cqc(parts, periods):
    """Complete quadratic combination with 5% damping, written out again here."""
    total = 0.0
    for a, ta in zip(parts, periods):
        for b, tb in zip(parts, periods):
            q = ta / tb
            total += a * b * 8 * 0.05 ** 2 * (1 + q) * q ** 1.5 / ((1 - q * q) ** 2 + 4 * 0.05 ** 2 * q * (1 + q) ** 2)
    return math.sqrt(max(total, 0.0))


def shake(b, r, model, base, wide):
    """The whole earthquake calculation: ways of shaking, their forces, their combination and 0.05 b off centre."""
    found = model.modes(3 * model.floors)
    strength = quake.ZONE_FACTOR[b["zone"]] / 2 * r["importance"] / (quake.RESPONSE_REDUCTION if b["zone"] != "II" else 3.0)
    corner, k = quake.SOIL[b["soil"]]
    masses = [(w / 9.81, w / 9.81, ops.nodeMass(t, 6)) for w, t in zip(model.weight, model.master)]
    periods, peaks, shares = [t for t, _ in found], {}, []
    pushes = {"x": [], "y": []}
    for t, shape in found:
        size = sum(m * s * s for ms, ss in zip(masses, shape) for m, s in zip(ms, ss))
        sa = 1 + 15 * t if t < 0.1 else 2.5 if t <= corner else k / t
        share = []
        for n, d in enumerate("xy"):
            pull = sum(ms[n] * ss[n] for ms, ss in zip(masses, shape))
            share.append(pull ** 2 / size / sum(m[0] for m in masses))
            pushes[d].append([[strength * sa * 9.81 * pull / size * m * s for m, s in zip(ms, ss)] for ms, ss in zip(masses, shape)])
        shares.append(share)
    out = {}
    for n, d in enumerate("xy"):
        runs = [model.solve(p) for p in pushes[d]]
        shears = [cqc([sum(f[n] for f in p[q:]) for p in pushes[d]], periods) for q in range(model.floors)]
        up = max(1.0, base[d]["static"] / shears[0])
        off = model.solve([[0.0, 0.0, 0.05 * wide[d] * f] for f in base[d]["push"]])
        peaks[d] = {key: [up * cqc([run[1][key][q] for run in runs], periods) + abs(off[1][key][q]) for q in range(12)] for key in model.part}
        drift = 0.0
        for (i, j, level) in model.node:
            if level > 0:
                low = (i, j, level - 1) if level > 1 else (i, j, -1)
                step = lambda run: run[0][(i, j, level)][n] - run[0][low][n]  # noqa: E731, B023
                tall = r["tall"][level - 1] + (r["footDepth"] if level == 1 else 0)
                drift = max(drift, (up * cqc([step(run) for run in runs], periods) + abs(step(off))) / tall)
        out[d] = {"shear": up * shears[0], "drift": drift}
    return found, shares, peaks, out


def pick(rows):
    """The spread of a list of (app, OpenSees): the least and largest ratio, and the ratio of the largest values."""
    big = max(o for _, o in rows)
    ratios = [a / o for a, o in rows if o > 0.25 * big]
    return {"least": round(min(ratios), 4), "most": round(max(ratios), 4), "middle": round(sorted(ratios)[len(ratios) // 2], 4),
            "largestApp": round(max(a for a, _ in rows), 3), "largestOpenSees": round(big, 3), "count": len(ratios), "low": sum(x < 0.95 for x in ratios)}


def compare(b):
    problems = building.validate(b)
    assert not problems, problems
    r = building.loads(b)
    whole = frame.analyse(b, r, apart=True)
    sway = whole["sway"]
    model = Model(b, r, cracked=True)
    wide = {"x": model.y[-1], "y": model.x[-1]}
    h = sum(r["tall"])
    base = {}
    for d in "xy":
        # The least push of Cl. 7.6, worked out again from the total weight.
        length = model.x[-1] if d == "x" else model.y[-1]
        t = min(0.075 * h ** 0.75, 0.09 * h / math.sqrt(length))
        less = quake.RESPONSE_REDUCTION if b["zone"] != "II" else 3.0  # an ordinary frame there
        ah = max(quake.ZONE_FACTOR[b["zone"]] / 2 * r["importance"] / less * quake.spectrum(t, b["soil"]), quake.MIN_PERCENT[b["zone"]] / 100)
        total = sum(model.weight)
        squares = [w * z * z for w, z in zip(model.weight, model.z[1:])]
        base[d] = {"static": ah * total, "push": [ah * total * s / sum(squares) for s in squares]}
    found, shares, peaks, moved = shake(b, r, model, base, wide)
    out = {"periods": [], "shear": {}, "drift": {}}
    app = sway["directions"]["x"]["modes"]
    for n in range(3):
        out["periods"].append([round(app[n]["period"], 5), round(found[n][0], 5)])
    for d in "xy":
        out["shear"][d] = [round(sway["directions"][d]["base"], 3), round(moved[d]["shear"], 3)]
        out["drift"][d] = [round(sway["directions"][d]["drift"], 7), round(moved[d]["drift"], 7)]
    # Moments of the earthquake: one direction and 30% of the other, no wind. P-delta is off in both.
    mix = lambda key, q: max(peaks["x"][key][q] + 0.3 * peaks["y"][key][q], peaks["y"][key][q] + 0.3 * peaks["x"][key][q])  # noqa: E731
    beams, columns, axial = [], [], []
    for (name, level), ways in LAST["apart"]["beams"].items():
        for n, q in enumerate((4, 10)):
            beams.append((max(ways[d][n] for d in "xy"), mix(("beam", name, level), q)))
    for at, k in LAST["columns"]:
        c = {what: max(LAST["apart"]["columns"][d][(at, k)][what] for d in "xy") for what in ("x", "y", "axial")}
        keys = [key for key in model.part if key[0] == "column" and key[1] == at and (key[2] == k or (k == 1 and key[2] == 0))]
        for own, spots in (("x", (5, 11)), ("y", (4, 10))):
            columns.append((c[own], max(mix(key, q) for key in keys for q in spots)))
        axial.append((c["axial"], max(mix(key, 0) for key in keys)))
    out["beamsQuake"], out["columnsQuake"], out["axialQuake"] = pick(beams), pick(columns), pick(axial)
    out.update(steady(b, r))
    return out


def sum_up(forces):
    """The end forces of several loadings added up, for the parts that stood each time."""
    out = {}
    for one in forces:
        for key, v in one.items():
            out[key] = [p + q for p, q in zip(out.get(key, [0.0] * 12), v)]
    return out


def floor_by_floor(b, r, beams, held):
    """The dead load as it comes on a real building: every floor is made level on the floors that already stand, walls and finishes come when the frame is up."""
    people = lambda row: building.ROOF_LIVE if row["roof"] else building.USES[b["use"]][1]  # noqa: E731
    finish = lambda row: building.ROOF_FINISH if row["roof"] else building.FINISH  # noqa: E731

    def loads(level, late):
        spans, own = [], []
        for m in beams:
            for row in m["levels"]:
                if level in (None, row["level"]):
                    part = min((row["wall"] + row["live"] / m["span"] / people(row) * finish(row)) / (row["dead"] / m["span"]), 1.0)
                    part = part if late else 1 - part
                    spans.append((("beam", m["id"], row["level"]), part * (row["plainDead"] + row["own"]), [(part * p["dead"], p["at"]) for p in row["points"]], m["span"]))
                    # The even load has the moment of the slab's triangles and is a little heavier than they are. The columns only get what is there.
                    extra = part * ((row["plainDead"] + row["own"]) * m["span"] + sum(p["dead"] for p in row["points"]) - row["dead"]) / 2
                    own += [((*m[end], row["level"]), -extra) for end in ("from", "to")]
        own += [((*c["at"], one["level"]), next(x[2] for x in one["src"] if x[0] == "own")) for c in r["columns"] for one in c["storeys"] if level == one["level"]]
        return {"spans": spans, "joints": own}

    floors = max(len(c["storeys"]) for c in r["columns"])
    runs = [Model(b, r, cracked=False, upto=k, held=held).solve(**loads(k, False))[1] for k in range(1, floors + 1)]
    return sum_up([*runs, Model(b, r, cracked=False, held=held).solve(**loads(None, True))[1]])


def steady(b, r):
    """Dead and live load: hogging at the faces and sagging of every span, live load where it is worst. Full sections.
    Columns that do not shorten, all weight put on the finished frame at once, and floor by floor: with floors that cannot move sideways, as in the
    app, and with floors that are free to lean, as an uneven building does a little under its own weight."""
    out: dict = {}
    shorten, ways = frame._shorten, frame._dead_ways
    frame._shorten = lambda *a: {name: dict.fromkeys(shorten(*a)["dead"], 0.0) for name in ("dead", "live")}
    held = frame.analyse(b, r, apart=True)
    frame._shorten, frame._dead_ways = shorten, lambda s: [{**s, "dead": s["sunk"]}]
    sunk = frame.analyse(b, r, apart=True)
    frame._dead_ways = ways
    bars = {p["id"]: p["holds"] for p in building_design.design(b)["parts"] if p["kind"] == "beam"}
    for name, stiff in (("steady", False), ("steadyNoShortening", True), ("steadyFloorByFloor", False), ("steadyLeaning", False)):
        staged, stay = name in ("steadyFloorByFloor", "steadyLeaning"), int(name == "steadyFloorByFloor")
        model = Model(b, r, cracked=False, stiff_columns=stiff, held=stay)
        load_of = {(m["id"], row["level"]): row for m in model.beams for row in m["levels"]}
        dead = [(("beam", m["id"], row["level"]), row["plainDead"] + row["own"], [(p["dead"], p["at"]) for p in row["points"]], m["span"]) for m in model.beams for row in m["levels"]]
        dead += [(("beam", t["id"], 0), t["even"], [(p["dead"], p["at"]) for p in t["points"]], t["span"]) for t in model.plinths]
        lives = {key: model.solve(spans=[(("beam", *key), row["plainLive"], [(p["live"], p["at"]) for p in row["points"]], next(m["span"] for m in model.beams if m["id"] == key[0]))])[1]
                 for key, row in load_of.items()}
        first = floor_by_floor(b, r, model.beams, stay) if staged else model.solve(spans=dead)[1]
        hogs, sags = [], []
        whole = sunk if staged else held
        for m in model.beams:
            L, n = m["span"], 0 if m["from"][1] == m["to"][1] else 1
            faces = [model.cols[tuple(m[end])]["bD"[n]] / 2000 for end in ("from", "to")]
            for row in m["levels"]:
                key = ("beam", m["id"], row["level"])
                hog = sag = 0.0
                for s in range(frame.STATIONS + 1):
                    x = faces[0] + (L - sum(faces)) * s / frame.STATIONS

                    def at(forces, w, points):
                        """Sagging moment at x, from the forces that OpenSees gives at the left end."""
                        f = forces[key]
                        return f[2] * x + f[4] - w * x * x / 2 - sum(p * (x - a) for p, a in points if a < x)  # noqa: B023
                    g = at(first, row["plainDead"] + row["own"], [(p["dead"], p["at"]) for p in row["points"]])
                    qs = [at(one, row["plainLive"] if k == key[1:] else 0.0, [(p["live"], p["at"]) for p in row["points"]] if k == key[1:] else []) for k, one in lives.items()]
                    if staged:  # live load where it is worst on this floor, and on all of the other floors or on none
                        qs = [q for k, q in zip(lives, qs) if k[1] == key[2]] + [sum(q for k, q in zip(lives, qs) if k[1] != key[2])]
                    sag = max(sag, 1.5 * (g + sum(q for q in qs if q > 0)))
                    hog = max(hog, -1.5 * (g + sum(q for q in qs if q < 0)))
                ours = whole["apart"]["beams"][m["id"]][row["level"]]["steady"]
                hogs.append((ours["hogging"][0], hog))
                sags.append((ours["sagging"][0], sag))
        out[name] = {"hogging": pick(hogs), "sagging": pick(sags)}
        if staged:
            safe = frame.analyse(b, r, apart=True)["apart"]["beams"]  # what the app designs for, the worse of the two
            spots = [(m["id"], row["level"]) for m in model.beams for row in m["levels"]]
            for what, rows in (("hogging", hogs), ("sagging", sags)):
                out[name][what + "Design"] = pick([(safe[one][level]["steady"][what][0], o) for (one, level), (_, o) in zip(spots, rows)])
            # What decides in the end: do the bars that the app puts there hold the bending that OpenSees finds?
            uses = [(o / bars[one][what], one, level, what) for what, rows in (("hogging", hogs), ("sagging", sags)) for (one, level), (_, o) in zip(spots, rows)]
            worst = max(uses)
            out[name]["bars"] = {"places": len(uses), "short": sum(u > 1.01 for u, *_ in uses), "most": round(worst[0], 3), "at": [*worst[1:]],
                                 "bending": {one: [round(max(o for (n, _), (_, o) in zip(spots, rows) if n == one), 2) for rows in (hogs, sags)] for one in dict.fromkeys(n for n, _ in spots)}}
    return out


LAST = {}
_real = frame._sideways


def _watch(*a, **k):
    LAST.update(got := _real(*a, **k))
    return got


if __name__ == "__main__":
    frame._sideways = _watch
    frame.SWAY_LIMIT = 9.0  # P-delta off
    with multiprocessing.get_context("fork").Pool() as pool:  # each building in a process of its own
        found = pool.map(compare, BUILDINGS.values(), chunksize=1)
    result = {"program": f"OpenSees {ops.version()}", "buildings": {name: {"input": b, **one} for (name, b), one in zip(BUILDINGS.items(), found)}}
    path = pathlib.Path(__file__).parent.parent / "tests" / "data" / "opensees.json"
    path.write_text(json.dumps(result, indent=1) + "\n")
    for name, one in result["buildings"].items():
        print("\n" + name)
        for k, v in one.items():
            if k != "input":
                print("  ", k, json.dumps(v))
