"""
cuts.py

One kind of bar in a part, as a line of the bar list: how many, how long, how
bent. The weight of a part comes from the same lines, so that the bar list, the
quantities and the cost agree.
"""

from __future__ import annotations

from typing import Any


def cut(what: str, shape: str, dia: int, count: float, length: float | None, dims: str = "", metres: float | None = None) -> dict[str, Any]:
    """count: not rounded, as in the quantities; the bar list rounds it up. length: m of one bar when cut.
    metres: all of them together, for bars of many lengths (length None)."""
    return {"what": what, "shape": shape, "dia": int(dia), "count": count, "length": length, "dims": dims, "metres": count * length if length is not None else metres}


def weigh(cuts: list[dict[str, Any]]) -> dict[int, float]:
    """kg by diameter."""
    out: dict[int, float] = {}
    for c in cuts:
        out[c["dia"]] = out.get(c["dia"], 0.0) + c["metres"] * c["dia"] ** 2 / 162.2
    return out


def times(cuts: list[dict[str, Any]], n: float) -> list[dict[str, Any]]:
    return [{**c, "count": c["count"] * n, "metres": c["metres"] * n} for c in cuts]
