"""
refresh_prices.py

Reads the newest shop price of steel bars from the Ministry of Steel's monthly
report on the Press Information Bureau's site, and writes it to
web/src/monthly.json. Run every day by .github/workflows/prices.yml.

The price is only taken if the report still says what the page tells the user:
10 mm TMT bars, four cities, GST included. It must also be for a newer month
and close to the last one. Otherwise the file is left alone, and the page goes
on showing the last good price with its own date.
"""

import calendar
import datetime as dt
import html
import http.cookiejar
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "web" / "src" / "monthly.json"
SITE = "https://www.pib.gov.in/"
LIST = SITE + "allRel.aspx?reg=3&lang=1"
STEEL = "18"  # the Ministry of Steel in the site's list
FIELD = "ctl00$ContentPlaceHolder1$"
MONTHS = [m.lower() for m in calendar.month_abbr]
LOW, HIGH = 40, 120  # rupees for each kg that a shop price can be
JUMP = 0.25  # a larger change in one step is looked at by a person first
LATE = 75  # days after the end of a month by which the next report must be out


TRIES = 4  # the site is slow at times


class Unreadable(Exception):
    """The report is there but does not say what is expected."""


def text_of(page):
    page = re.sub(r"(?s)<(script|style).*?</\1>", " ", page)
    return re.sub(r"(\s*\|\s*)+", " | ", re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "|", page))))


def month_end(name, year):
    """'Nov', '26' -> 2026-11-30"""
    m, y = MONTHS.index(name.lower()), 2000 + int(year)
    return dt.date(y, m, calendar.monthrange(y, m)[1])


def read(page):
    """The prices in a report as [(last day of the month, rupees for a kg)], oldest first. None if it has no price table."""
    text = text_of(page)
    head = re.search(r"Product((?: \| [A-Z][a-z]{2}-\d\d)+) \|", text)
    if not head:
        return None
    months = [month_end(*m) for m in re.findall(r"([A-Z][a-z]{2})-(\d\d)", head[1])]
    row = re.search(r"TMT \(10 mm\)((?: \| (?:₹ ?(?:\| )?)?[\d,]{5,8})+) \|", text)
    if not row:
        raise Unreadable("The price table has no row for 10 mm TMT bars.")
    prices = [int(p.replace(",", "")) / 1000 for p in re.findall(r"[\d,]{5,8}", row[1])]
    if len(prices) != len(months):
        raise Unreadable(f"The table has {len(months)} months and {len(prices)} prices.")
    if months != sorted(set(months)):
        raise Unreadable("The months are not in order.")
    note = text[row.end():row.end() + 1500].replace(" | ", " ")
    if not re.search(r"inclusive of GST", note) or not all(c in note for c in ("Kolkata", "Delhi", "Mumbai", "Chennai")):
        raise Unreadable("The note under the table no longer says that GST is in, or names other cities.")
    if not all(LOW <= p <= HIGH for p in prices):
        raise Unreadable(f"A price is not between {LOW} and {HIGH} rupees for a kg: {prices}.")
    return list(zip(months, prices))


def newer(stored, found, url, today):
    """The entry to store, or None if the report has nothing new."""
    date, price = found[-1]
    if date <= dt.date.fromisoformat(stored["date"]):
        return None
    if date > today:
        raise Unreadable(f"The report is for {date}, which has not ended.")
    if abs(price / stored["price"] - 1) > JUMP:
        raise Unreadable(f"The price went from {stored['price']} to {price}. Check it by hand.")
    entry = {**stored, "date": date.isoformat(), "price": round(price, 2), "url": url}
    if len(found) > 1:
        entry["before"] = {"date": found[-2][0].isoformat(), "price": round(found[-2][1], 2)}
    return entry


def fields(page, target, **more):
    """What the site's own list sends back when a choice is made in it."""
    data = {html.unescape(n): html.unescape(v) for n, v in re.findall(r'<input type="hidden" name="([^"]*)"[^>]*?value="([^"]*)"', page)}
    for name, body in re.findall(r'(?s)<select name="([^"]*)".*?>(.*?)</select>', page):
        chosen = re.search(r'<option selected="selected" value="([^"]*)"', body) or re.search(r'value="([^"]*)"', body)
        if chosen:
            data[name] = chosen[1]
    data["__EVENTTARGET"] = FIELD + target
    data.update({FIELD + k: v for k, v in more.items()})
    return data


def reports(page):
    """Release numbers in the list whose title sounds like the monthly report, newest first."""
    links = re.findall(r"""(?s)<a[^>]*href=["'][^"']*PRID=(\d+)[^"']*["'][^>]*>(.*?)</a>""", page)
    word = re.compile(r"steel.*(output|demand|production|consumption|price)|(output|demand|production|consumption|price).*steel", re.I | re.S)
    return sorted({int(n) for n, title in links if word.search(html.unescape(title))}, reverse=True)


def patient(ask, pause=20):
    """The answer of a slow site: asks again a few times, waiting longer each time."""
    for turn in range(1, TRIES + 1):
        try:
            return ask()
        except OSError:
            if turn == TRIES:
                raise
            time.sleep(pause * turn)


def look(today):
    """The newest report with a price table: (its prices, its address), or None."""
    web = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    web.addheaders = [("User-Agent", "rc-price-check/1.0")]

    def get(url, data=None):
        def ask():
            with web.open(url, urllib.parse.urlencode(data).encode() if data else None, timeout=60) as answer:
                return answer.read().decode("utf-8", "replace")
        return patient(ask)

    page = get(LIST)
    page = get(LIST, fields(page, "ddlMinistry", ddlMinistry=STEEL, ddlday="0"))
    for back in (today, today.replace(day=1) - dt.timedelta(days=1)):
        listed = get(LIST, fields(page, "ddlMonth", ddlMinistry=STEEL, ddlday="0", ddlMonth=str(back.month), ddlYear=str(back.year)))
        for number in reports(listed):
            url = f"{SITE}PressReleasePage.aspx?PRID={number}"
            found = read(get(url))
            if found:
                return found, url
    return None


def main():
    today = dt.date.today()
    stored = json.loads(FILE.read_text(encoding="utf-8"))
    try:
        got = look(today)
    except OSError as problem:  # tomorrow's run asks again; it only matters once the price is old
        print(f"The site did not answer. {problem}")
        got = None
    entry = newer(stored["steel"], *got, today) if got else None
    if entry:
        FILE.write_text(json.dumps({**stored, "steel": entry}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"New steel price: {entry['price']} rupees for a kg, {entry['date']}")
        return 0
    age = (today - dt.date.fromisoformat(stored["steel"]["date"])).days
    print(f"Nothing newer than {stored['steel']['date']}.")
    if age > LATE:
        print(f"That is {age} days ago. The report may have moved: check {LIST}")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Unreadable as problem:
        sys.exit(f"The price was not changed. {problem}")
