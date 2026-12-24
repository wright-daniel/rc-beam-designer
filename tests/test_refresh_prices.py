"""The reader of the monthly steel price, against the layout of the report of December 2026."""

import datetime as dt
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("refresh_prices", Path(__file__).resolve().parent.parent / "tools" / "refresh_prices.py")
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)

NOTE = ("Note: Prices are inclusive of GST and shown in ₹/tonne, based on average prices of 2<sup>nd</sup> fortnight "
        "from four metro cities—Kolkata, Delhi, Mumbai, and Chennai.")


def report(months=("Sep-26", "Oct-26", "Nov-26"), prices=("65,298", "66,645", "66,020"), note=NOTE, name="TMT (10 mm)"):
    cells = lambda list_: "".join(f"<td><p>{c}</p></td>\n" for c in list_)
    return (f"<p>1c. Steel Prices (in ₹/tonne)</p><table><tr>{cells(['Product', *months, 'MoM %', 'YoY %'])}</tr>"
            f"<tr>{cells([name, *('₹ ' + p for p in prices), '-0.9', '25.1'])}</tr>"
            f"<tr>{cells(['HR Coil (2 mm)', '₹ 76,085', '₹ 77,620', '₹ 77,702', '0.1', '36.4'])}</tr></table><p>{note}</p>")


STORED = {"source": "x", "date": "2026-10-31", "price": 66.65, "url": "old", "note": "n"}
TODAY = dt.date(2026, 12, 24)


def test_reads_the_months_and_prices_for_a_kg():
    assert r.read(report()) == [(dt.date(2026, 9, 30), 65.298), (dt.date(2026, 10, 31), 66.645), (dt.date(2026, 11, 30), 66.02)]


def test_other_releases_have_no_price():
    assert r.read("<p>Ministry of Steel to hold Open House on Steel Import Issues</p>") is None


@pytest.mark.parametrize("page", [
    report(note=NOTE.replace("inclusive", "exclusive")),
    report(note=NOTE.replace("Chennai", "Pune")),
    report(name="TMT (12 mm)"),
    report(prices=("65,298", "66,645")),
    report(prices=("65,298", "66,645", "6,602")),
    report(months=("Nov-26", "Oct-26", "Sep-26")),
])
def test_a_report_that_changed_is_not_used(page):
    with pytest.raises(r.Unreadable):
        r.read(page)


def test_only_a_newer_month_is_stored():
    entry = r.newer(STORED, r.read(report()), "new", TODAY)
    assert (entry["date"], entry["price"], entry["url"]) == ("2026-11-30", 66.02, "new")
    assert entry["before"] == {"date": "2026-10-31", "price": 66.64} or entry["before"]["price"] == pytest.approx(66.645, abs=0.006)
    assert r.newer({**STORED, "date": "2026-11-30"}, r.read(report()), "new", TODAY) is None


def test_a_big_jump_or_a_future_month_waits_for_a_person():
    with pytest.raises(r.Unreadable):
        r.newer({**STORED, "price": 45}, r.read(report()), "new", TODAY)
    with pytest.raises(r.Unreadable):
        r.newer(STORED, r.read(report()), "new", dt.date(2026, 11, 20))


def test_the_list_gives_only_the_monthly_reports():
    page = """<a href='/PressReleasePage.aspx?PRID=2346003&reg=3'>Steel Output and Demand Rises in April–November 2026</a>
      <a href='/PressReleasePage.aspx?PRID=2353429&reg=3'>CLOSURE OF SAIL SCHOOLS</a>
      <a href='/PressReleasePage.aspx?PRID=2341960&reg=3'>Domestic Steel Demand Remains Strong as Prices Show Stability</a>"""
    assert r.reports(page) == [2346003, 2341960]


def test_a_slow_site_is_asked_again_but_not_for_ever():
    answers = iter([TimeoutError(), TimeoutError(), "page"])

    def ask():
        a = next(answers)
        if isinstance(a, Exception):
            raise a
        return a

    assert r.patient(ask, pause=0) == "page"
    asked = []

    def never():
        asked.append(1)
        raise TimeoutError
    with pytest.raises(TimeoutError):
        r.patient(never, pause=0)
    assert len(asked) == r.TRIES


@pytest.mark.parametrize("age, code", [(24, 0), (90, 1)])
def test_no_answer_only_fails_once_the_price_is_old(monkeypatch, tmp_path, age, code):
    stored = tmp_path / "monthly.json"
    text = r.json.dumps({"steel": {**STORED, "date": (dt.date.today() - dt.timedelta(days=age)).isoformat()}})
    stored.write_text(text, encoding="utf-8")
    monkeypatch.setattr(r, "FILE", stored)

    def silent(_today):
        raise TimeoutError
    monkeypatch.setattr(r, "look", silent)
    assert r.main() == code
    assert stored.read_text(encoding="utf-8") == text
