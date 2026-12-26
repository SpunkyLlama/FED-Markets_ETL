# FED-Markets_ETL

Keeps `data/market-briefing-data.csv` current for the recurring markets briefing.
Personal reference, not investment advice.

## How it works

`.github/workflows/refresh.yml` runs weekdays at 22:30 UTC (and on demand). It runs the
offline tests, then `python -m etl.fetch`. If anything changed, a second job commits the CSV and
opens a PR. They are split because the first runs third-party packages, so its token is read-only.

| Piece | Role |
|-------|------|
| `etl/series.py` | Which metric comes from which source |
| `etl/fetch.py` | Network fetch (FRED, Yahoo Finance) and the CLI |
| `etl/files.py` | Regional Fed spreadsheets: crowd mood and market-implied rates |
| `etl/core.py` | CSV I/O, YoY/MoM transforms, reconciliation (no network) |
| `etl/views.py` | Checks `data/policy-views.csv`; run by hand, not by the weekday job |
| `etl/cite.py` | Fills blank `url` citations and checks each one has a Chicago entry |
| `data/citations.csv` | One Chicago notes-and-bibliography entry per cited page |
| `etl/test_etl.py`, `etl/test_views.py` | Offline tests |
| `requirements.in`, `requirements.txt` | Packages we ask for; the exact versions and hashes the job installs |
| `data/last_run.json` | Counts of rows added / revised / corrected, plus any conflicts |

## Reconciliation rules

- New (metric, date): appended as `verified`.
- Same value, previously `unverified`/`estimate`: upgraded to `verified`.
- Monthly value changed: treated as a revision; the old value goes in `note`.
- Daily value changed on an `unverified` row: corrected, old value in `note`.
- Daily value differs from a `verified` row: **not overwritten**. It shows up under
  `conflicts` in `last_run.json` and as a workflow warning, for you to decide.
- A stock index close is stored only after 16:30 New York time that day, so a run during market
  hours skips it. Gold always skips the current day.
- Rows are never deleted. A missing base month (Oct 2025 CPI) produces no YoY row, not a guess.

## Setup

1. Get a free FRED API key: <https://fred.stlouisfed.org/docs/api/api_key.html>
2. Repo Settings > Secrets and variables > Actions > new secret `FED_API_KEY` (the workflow maps it to the `FRED_API_KEY` variable the script reads).
3. Merge this branch, then run the workflow once manually with `lookback_days` = 400 to backfill.

Run locally:

```bash
pip install -r requirements.txt
python -m unittest discover -s etl -t . -v
FRED_API_KEY=... python -m etl.fetch --dry-run
python -m etl.fetch --providers nyfed,sffed,atlfed --dry-run   # no FRED key needed
```

## Citations

Every row of `data/market-briefing-data.csv` has a `url` column (the last one): the page a reader
opens to check the value. The job fills it for every series it fetches (`cite_url` in
`etl/series.py`). A row added by hand records the page that was actually read; a figure seen only in
a search summary stays `unverified`. Never guess a link: a blank `url` means no page was recorded.

The dashboard formats sources in Chicago notes-and-bibliography style from `data/citations.csv`
(author, title, container, kind, published; one row per url). A new source needs a row there.

```bash
python -m etl.cite            # fill blank urls it can derive (never changes a recorded one)
python -m etl.cite --check    # every recorded url has a Chicago entry; the tests check this too
```

## Crowd mood and market-implied rates

| Metric | Source | Frequency |
|--------|--------|-----------|
| `mood_infl_exp_1y_pct`, `mood_infl_exp_3y_pct` | NY Fed consumer survey: median expected inflation | Monthly |
| `mood_job_loss_prob_pct` | NY Fed consumer survey: average chance of losing one's job within 12 months | Monthly |
| `mood_news_index` | SF Fed news sentiment, Sunday reading; above 0 is positive | Weekly |
| `mkt_hike_prob_pct` | Atlanta Fed: chance the average rate is above today's target range, over the first 3-month window that has not started | Daily |
| `mkt_rate_dec2027_pct` | Atlanta Fed: expected average rate over the 3 months from Dec 15, 2027 | Daily |

- `mkt_hike_prob_pct` is **not** the odds of a hike at the next meeting (`fomc_hike_odds_pct`). Its
  window rolls each quarter and its baseline moves with each Fed decision, so compare two readings
  only when their notes name the same window and range.
- If a source changes its file layout, the metric shows up under `errors` in `last_run.json`.

### Credits

- Source: Survey of Consumer Expectations, © 2013-2026 Federal Reserve Bank of New York (FRBNY). The
  SCE data are available without charge at <http://www.newyorkfed.org/microeconomics/sce> and may be
  used subject to license terms posted there. FRBNY disclaims any responsibility for this analysis
  and interpretation of Survey of Consumer Expectations data.
- Source: Federal Reserve Bank of San Francisco, Daily News Sentiment Index; Shapiro, Sudhof and
  Wilson (2020), "Measuring News Sentiment."
- Source: Federal Reserve Bank of Atlanta, Market Probability Tracker, which uses CME Group market
  data with CME's permission. Personal and educational use only; not an official forecast of the
  Atlanta Fed or the FOMC.

## Policy views

`data/policy-views.csv` holds what institutions and researchers expect the Fed to do. It is edited by
hand each edition and kept apart from the main CSV because its figures are about future dates.

- **Forecasters:** Fed officials, NY Fed survey of dealers and investors, Philadelphia Fed survey, CBO, OECD, IMF.
- **Researchers:** one view each from PIIE, Brookings, EPI (left-leaning) and AEI (right-leaning): the
  newest piece that takes a position on rates. It drops off after 90 days.
- `read` says whether we read the page itself (`source`) or only a search summary (`snippet`).
- Old rows stay in the file as a record. After editing, run `python -m etl.views`: it lists mistakes,
  what is current, and any research group with no recent view.

## Not automated (stays in the manual "update report" flow)

Hike/cut odds, supercore services, share of CPI categories above 3%, real average hourly
earnings, Fed speaker remarks, Hormuz status, US-Japan 2-yr spread, BOJ policy rate, and the
JGB 10-yr (FRED only carries a monthly OECD series). Core CPI/PCE and payrolls come from FRED,
which mirrors BLS/BEA, so the first-print timing can lag the agency release by a day.
