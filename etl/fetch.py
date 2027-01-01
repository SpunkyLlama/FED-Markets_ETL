"""Refresh data/market-briefing-data.csv from FRED, Yahoo Finance and regional Fed spreadsheets.

    FRED_API_KEY=... python -m etl.fetch                  # normal run
    python -m etl.fetch --dry-run                          # print what would change
    python -m etl.fetch --lookback-days 400                # first-run backfill
    python -m etl.fetch --providers nyfed,sffed            # only these sources (no FRED key needed)

Only the metrics in etl/series.py are touched. Everything else in the CSV
(hike odds, supercore, Hormuz notes, ...) stays manual.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from zoneinfo import ZoneInfo

from . import core, files
from .series import SPECS, EXTRA_MONTHS, cite_url


def redact(text, secret=None):
    """Strip API keys from error text: requests puts the full URL, query string included, in HTTPError.
    `secret` is also removed wherever it appears, in case an error quotes it in some other form."""
    text = str(text)
    if secret:
        text = text.replace(secret, "REDACTED")
    return re.sub(r"(api_key=)[^&\s'\"]+", r"\1REDACTED", text)


# ---------- network fetchers (lazy imports so tests need no deps) ----------
def fetch_fred(series_id, api_key, start):
    import requests
    r = requests.get(
        "https://api.stlouisfed.org/fred/series/observations",
        params={"series_id": series_id, "api_key": api_key, "file_type": "json",
                "observation_start": start},
        timeout=30,
    )
    r.raise_for_status()
    return {o["date"]: float(o["value"]) for o in r.json()["observations"] if o["value"] != "."}


def fetch_yf(ticker, start):
    import yfinance as yf
    hist = yf.Ticker(ticker).history(start=start, auto_adjust=False)
    return {d.strftime("%Y-%m-%d"): round(float(v), 2) for d, v in hist["Close"].dropna().items()}


# ---------- collection ----------
def _months_back(date, n):
    t = date.year * 12 + date.month - 1 - n
    return dt.date(t // 12, t % 12 + 1, 1)


def last_us_close(now):
    """Date of the latest finished US stock session day at `now` (timezone-aware). The market closes at
    16:00 New York time; 30 minutes are added for the closing prices to reach Yahoo. Weekends and
    holidays need no care: they have no bar to keep or drop."""
    ny = now.astimezone(ZoneInfo("America/New_York"))
    return ny.date() if ny.time() >= dt.time(16, 30) else ny.date() - dt.timedelta(days=1)


def collect(today, lookback_days, fred_key, last_stored, fred=fetch_fred, yf=fetch_yf, last_values=None,
            sheets=None, providers=None, now=None):
    """Return (observations, errors). `last_stored` = {metric: latest stored obs_date};
    `last_values` = {metric: value of that latest stored row}. `sheets` fetches the regional Fed
    spreadsheets (main passes files.fetch_file; None skips them). `providers` limits the run.
    `now` is used to drop stock index bars from an unfinished session (main passes it; None keeps all)."""
    last_values = last_values or {}
    start_daily = today - dt.timedelta(days=lookback_days)
    start_month = _months_back(today, 6 if lookback_days < 200 else lookback_days // 30 + 1)
    obs, errors = [], []
    spx_raw = {}

    for s in SPECS:
        if (providers and s.provider not in providers) or (s.provider in files.SOURCES and sheets is None):
            continue
        try:
            if s.kind in ("yoy", "mom", "diff"):
                fetch_from = _months_back(start_month, EXTRA_MONTHS[s.kind]).isoformat()
            elif s.kind == "changes":
                fetch_from = (today - dt.timedelta(days=400)).isoformat()
            else:
                fetch_from = start_daily.isoformat()
            if s.series == "^GSPC":  # extra history for the YTD calculation: back to the last year-end
                # that any close in the daily window is measured against
                fetch_from = min(fetch_from, dt.date(start_daily.year - 1, 12, 15).isoformat())

            notes = {}
            if s.provider in files.SOURCES:
                found = sheets(s.provider, s.series, (start_month if s.freq == "M" else start_daily).isoformat())
                pts = {d: v for d, (v, _) in found.items()}
                notes = {d: n for d, (_, n) in found.items() if n}
            elif s.provider == "fred":
                pts = fred(s.series, fred_key, fetch_from)
            else:
                pts = yf(s.series, fetch_from)
            if s.us_close and now is not None:   # before spx_raw, so the YTD figure is covered too
                cutoff = last_us_close(now).isoformat()
                pts = {d: v for d, v in pts.items() if d <= cutoff}
            if s.series == "^GSPC":
                spx_raw = pts

            if s.kind in ("yoy", "mom", "diff"):
                vals = core.transform_monthly(pts, s.kind)
                vals = {d: v for d, v in vals.items() if d >= start_month.isoformat()}
            elif s.kind == "changes":
                vals = core.change_points(pts)
                floor = last_stored.get(s.metric, "")
                vals = {d: v for d, v in vals.items() if d > floor}
                # A decision is stored on its announcement date (from the statement); FRED
                # dates the same move on its effective date, a day later. A "change" to the
                # value already stored is not a change, so skip it rather than duplicate it.
                prev = last_values.get(s.metric)
                for d in sorted(vals):
                    if prev is not None and core.same(vals[d], prev):
                        del vals[d]
                    else:
                        prev = vals[d]
            else:
                # Monthly levels (unemployment, participation) are dated the 1st of the
                # reference month, so they need the month window: the daily window would
                # drop them, since the jobs report lands 3+ weeks after that date.
                floor = start_month if s.freq == "M" else start_daily
                vals = {d: v for d, v in pts.items() if d >= floor.isoformat()}
                if s.settled_only:  # gold futures trade ~24h; today's bar is unsettled
                    vals = {d: v for d, v in vals.items() if d < today.isoformat()}

            for d, v in sorted(vals.items()):
                obs.append(core.Obs(d, s.freq, s.metric, v, s.unit, s.source, notes.get(d, s.note), s.revisable_days,
                                    cite_url(s)))
        except Exception as e:  # one bad series must not sink the run
            errors.append("%s (%s): %s: %s" % (s.metric, s.series, type(e).__name__, redact(e, fred_key)))

    # S&P YTD % for each close in the daily window, measured against the last close of the year
    # before that close's year. (Measuring against today's year dropped the Dec 31 full-year
    # figure when the first January run came before the first January close.)
    spx_url = cite_url(next(x for x in SPECS if x.metric == "spx_close"))
    for d in sorted(x for x in spx_raw if x >= start_daily.isoformat()):
        prior = [x for x in spx_raw if x < d[:4] + "-01-01"]
        if not prior:
            continue
        base = max(prior)
        ytd = (spx_raw[d] / spx_raw[base] - 1) * 100
        obs.append(core.Obs(d, "D", "spx_ytd_pct", round(ytd, 1), "pct", "Yahoo Finance",
                            "vs %s close" % base, url=spx_url))
    return obs, errors


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="data/market-briefing-data.csv")
    ap.add_argument("--report", default="data/last_run.json")
    ap.add_argument("--lookback-days", type=int, default=10)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--providers", help="comma-separated subset of: fred,yf," + ",".join(files.SOURCES))
    a = ap.parse_args(argv)

    known = {"fred", "yf", *files.SOURCES}
    providers = set(a.providers.split(",")) if a.providers else known
    if providers - known:
        ap.error("unknown provider: " + ", ".join(sorted(providers - known)))
    key = os.environ.get("FRED_API_KEY")
    if not key and "fred" in providers:
        print("FRED_API_KEY is not set", file=sys.stderr)
        return 2

    now = dt.datetime.now(dt.timezone.utc)
    today = now.date()
    rows = core.load_csv(a.csv)
    last_stored, last_values = {}, {}
    for r in rows:
        if r["obs_date"] >= last_stored.get(r["metric"], ""):
            last_stored[r["metric"]] = r["obs_date"]
            last_values[r["metric"]] = r["value"]

    obs, errors = collect(today, a.lookback_days, key, last_stored, last_values=last_values,
                          sheets=files.fetch_file, providers=providers, now=now)
    for e in errors:
        print("::warning::fetch failed: " + e)
    if not obs:
        print("::error::no observations fetched", file=sys.stderr)
        return 1

    rows, rep = core.reconcile(rows, obs, today.isoformat())
    detail = {"run_date": today.isoformat(), "counts": rep.summary(), "errors": errors,
              "revised": rep.revised, "corrected": rep.corrected, "updated": rep.updated, "conflicts": rep.conflicts}
    print(json.dumps(detail["counts"]))
    for c in rep.conflicts:
        print("::warning::conflict (not overwritten): %s stored=%s fetched=%s [%s]" % c)

    if not a.dry_run:
        core.save_csv(a.csv, rows)
        with open(a.report, "w") as f:
            json.dump(detail, f, indent=2, default=list)
    return 0


if __name__ == "__main__":
    sys.exit(main())
