"""Fill the `url` (citation) column for rows stored before it existed.

    python -m etl.cite            # rewrites data/market-briefing-data.csv in place
    python -m etl.cite --check    # every recorded url has a Chicago entry in data/citations.csv

The dashboard formats each source in Chicago notes-and-bibliography style from
data/citations.csv (one row per url): author, title, container, kind, published.
kind: dataset | press release | statement | transcript | page | descriptive
(a description, not a title, so it is not set in quotation marks). Leave published
blank for a page that is updated continuously: the note then gives the access date.

Safe to run again: it only fills blank urls, never changes a recorded one.
Rows the job fetched get their series page. Manual rows get a link only when the
document behind them was read and is listed in READ below; a news recap or an
`edition` row with no recorded page stays blank, and the dashboard says so.
"""
import argparse
import csv
import sys

from . import core
from .series import SPECS, cite_url

FED = "https://www.federalreserve.gov/newsevents/pressreleases/monetary%sa.htm"
BOJ = "https://www.boj.or.jp/en/mopo/mpmdeci/mpr_2026/%s.pdf"

# (metric, obs_date) -> the primary document the stored value was read from.
READ = {
    # Dec 10, 2025 statement set the range in effect until the Sep 16, 2026 hike.
    ("fed_funds_lower_pct", "2026-01-01"): FED % "20251210",
    ("fed_funds_upper_pct", "2026-01-01"): FED % "20251210",
    ("fed_funds_lower_pct", "2026-09-16"): FED % "20260916",
    ("fed_funds_upper_pct", "2026-09-16"): FED % "20260916",
    ("fed_funds_lower_pct", "2026-10-28"): FED % "20261028",
    ("fed_funds_upper_pct", "2026-10-28"): FED % "20261028",
    ("fed_funds_lower_pct", "2026-12-09"): FED % "20261209",
    ("fed_funds_upper_pct", "2026-12-09"): FED % "20261209",
    ("boj_rate_pct", "2026-09-01"): BOJ % "k260918a",
    ("boj_rate_pct", "2026-10-30"): BOJ % "k261030a",
    ("boj_rate_pct", "2026-12-18"): BOJ % "k261218a",
}


def _by_source():
    out = {(s.metric, s.source): cite_url(s) for s in SPECS}
    spx = next(s for s in SPECS if s.metric == "spx_close")
    out[("spx_ytd_pct", spx.source)] = cite_url(spx)
    return out


def backfill(rows):
    """Fill blank urls in place. Returns the number filled."""
    auto, n = _by_source(), 0
    for r in rows:
        if r.get("url"):
            continue
        url = auto.get((r["metric"], r["source"])) or READ.get((r["metric"], r["obs_date"]))
        if url:
            r["url"] = url
            n += 1
    return n


CITE_COLS = ["url", "author", "title", "container", "kind", "published"]
KINDS = {"dataset", "press release", "statement", "transcript", "page", "descriptive"}


def problems(rows, citations):
    """What stops a Chicago citation from being built: urls with no entry, and malformed entries."""
    out, by_url = [], {}
    for n, c in enumerate(citations, 2):
        if not c.get("url", "").startswith("https://"):
            out.append("citations line %d: url must start with https://" % n)
        if not c.get("author") or not c.get("title"):
            out.append("citations line %d: author and title are required" % n)
        if c.get("kind") not in KINDS:
            out.append("citations line %d: kind %r is not one of %s" % (n, c.get("kind"), sorted(KINDS)))
        if c.get("url") in by_url:
            out.append("citations line %d: duplicate url" % n)
        by_url[c.get("url")] = c
    missing = sorted({r["url"] for r in rows if r.get("url") and r["url"] not in by_url})
    out += ["no citation entry for " + u for u in missing]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="data/market-briefing-data.csv")
    ap.add_argument("--citations", default="data/citations.csv")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.check:
        with open(a.citations, newline="", encoding="utf-8") as f:
            r = csv.DictReader(f)
            bad = (["header does not match " + ",".join(CITE_COLS)] if r.fieldnames != CITE_COLS else []) \
                + problems(core.load_csv(a.csv), list(r))
        print("\n".join(bad) or "citations OK")
        return 1 if bad else 0
    rows = core.load_csv(a.csv)
    n = backfill(rows)
    core.save_csv(a.csv, rows)
    blank = sum(1 for r in rows if not r["url"])
    print("filled %d urls; %d of %d rows have none recorded" % (n, blank, len(rows)))


if __name__ == "__main__":
    sys.exit(main())
