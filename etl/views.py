"""Check data/policy-views.csv, the hand-kept file of what institutions and researchers expect.

    python -m etl.views                    # list problems, stale views and gaps in the roster
    python -m etl.views --as-of 2027-01-15

Run it after editing the file. It is deliberately not part of the weekday job: a typo in an
opinion row must not stop the market data from refreshing.

Picking a research view: the group's newest piece that takes a position on interest rates. Skip
newer pieces that do not (a post on Fed communication, say). Never pick by what the view is.

One row is one figure or one claim. Columns:
  as_of        date the view was published or finalized (YYYY-MM-DD, or YYYY-MM if that is all we have)
  group        fed | forecast | research
  institution, person
  basis        expects (a forecast) | argues (what the Fed should do)
  rate_view    where the source sees or wants the policy rate going next:
               up | hold | down | either; blank if it does not say
  measure, horizon, value, unit    the figure, if there is one; blank for a claim without one
  claim        one plain sentence, in our words
  read         source (we read the page or file itself) | snippet (seen only in a search summary)
  url, edition (date added), note
"""
import argparse
import csv
import datetime as dt
import re
import sys

COLS = ["as_of", "group", "institution", "person", "basis", "rate_view", "measure", "horizon",
        "value", "unit", "claim", "read", "url", "edition", "note"]
ALLOWED = {"group": {"fed", "forecast", "research"}, "basis": {"expects", "argues"},
           "rate_view": {"up", "hold", "down", "either", ""}, "read": {"source", "snippet"}}
# A fixed roster, so views are not picked because they agree with us. Change it on purpose, not per edition.
RESEARCH_ROSTER = ["PIIE", "Brookings", "EPI", "AEI"]
RESEARCH_DAYS = 90    # a research view older than this comes off the dashboard


def load(path):
    with open(path, newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        return r.fieldnames, list(r)


def _date(s):
    return dt.date.fromisoformat(s)


def key(r):
    return tuple(r[c] for c in ("institution", "person", "measure", "horizon", "as_of"))


def problems(fields, rows):
    """Return a list of 'line N: what is wrong'."""
    if fields != COLS:
        return ["header does not match the expected columns"]
    out, seen = [], set()
    for n, r in enumerate(rows, 2):
        def bad(msg):
            out.append("line %d (%s): %s" % (n, r["institution"], msg))
        if None in r or None in r.values():
            out.append("line %d: wrong number of columns" % n)
            continue
        for c, ok in ALLOWED.items():
            if r[c] not in ok:
                bad("%s is %r" % (c, r[c]))
        for c in ("institution", "claim"):
            if not r[c].strip():
                bad("%s is empty" % c)
        if not r["url"].startswith("https://"):
            bad("url is missing")
        monthly = re.fullmatch(r"\d{4}-\d{2}", r["as_of"])
        try:
            made = _date(r["as_of"] + "-01" if monthly else r["as_of"])
            if made > _date(r["edition"]):
                bad("as_of is after edition")
        except ValueError:
            bad("as_of or edition is not a date")
        if r["group"] == "research" and (monthly or not r["person"]):
            bad("a research view needs a full date and a named person")
        if r["value"]:
            try:
                float(r["value"])
            except ValueError:
                bad("value is not a number")
            if not (r["measure"] and r["horizon"] and r["unit"]):
                bad("a value needs a measure, horizon and unit")
        elif r["unit"]:
            bad("a unit without a value")
        if key(r) in seen:
            bad("duplicate row")
        seen.add(key(r))
    return out


def current(rows, today):
    """Rows to show: the newest set from each forecaster, and the newest view from each
    research group if it is under RESEARCH_DAYS old."""
    newest = {}
    for r in rows:
        newest[r["institution"]] = max(newest.get(r["institution"], ""), r["as_of"])
    keep = []
    for r in rows:
        if r["as_of"] != newest[r["institution"]]:
            continue
        if r["group"] == "research" and (today - _date(r["as_of"])).days > RESEARCH_DAYS:
            continue
        keep.append(r)
    return keep


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="data/policy-views.csv")
    ap.add_argument("--as-of", type=_date, default=dt.date.today())
    a = ap.parse_args(argv)
    fields, rows = load(a.csv)
    errs = problems(fields, rows)
    for e in errs:
        print("PROBLEM " + e)
    if errs:
        return 1
    live = current(rows, a.as_of)
    for r in live:
        fig = "%s %s%s (%s)" % (r["measure"], r["value"], r["unit"].replace("pct", "%"), r["horizon"]) if r["value"] else "-"
        print("%-10s %-28s %-7s %-7s %s" % (r["as_of"], (r["institution"] + " " + r["person"])[:28], r["rate_view"] or "-", r["read"], fig))
    for g in RESEARCH_ROSTER:
        if g not in {r["institution"] for r in live}:
            print("GAP no view from %s in the last %d days" % (g, RESEARCH_DAYS))
    print("%d rows, %d current" % (len(rows), len(live)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
