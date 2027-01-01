"""Metric -> source mapping.

Every metric key matches the existing CSV schema. Metrics not listed here
(fomc_hike_odds_pct, supercore, Hormuz status, Fed speaker remarks, real AHE)
stay manual: they are judgment calls or have no free daily feed.

mood_* is how the public feels (surveys and news tone). mkt_* is what CME options imply for the
policy rate over a 3-month window. That is not the odds of a move at one meeting, so it must not
be stored under fomc_hike_odds_pct.

kind:
  level   - take the series value as-is
  yoy     - 12-month % change of a monthly index (needs the index 12 months back)
  mom     - 1-month % change of a monthly index
  diff    - month-over-month change of a level (payrolls: PAYEMS is in thousands)
  changes - emit an event row only on dates where the value changes (policy rates)
"""
from dataclasses import dataclass
from urllib.parse import quote


@dataclass(frozen=True)
class Spec:
    metric: str
    provider: str          # "fred", "yf", or a spreadsheet source in etl/files.py
    series: str            # FRED series id, yfinance ticker, or the parser's selector
    kind: str              # level | yoy | mom | diff | changes
    freq: str              # D | M | event
    unit: str
    source: str            # goes into the CSV `source` column
    note: str = ""
    revisable_days: int = 0     # same-source daily values may be updated in place for this many days
    settled_only: bool = False  # drop today's bar: the series trades through the run, so it is partial
    us_close: bool = False      # drop a day's bar until the US stock market has closed that day


SPECS = [
    # ---- Daily markets (yfinance) ----
    Spec("spx_close", "yf", "^GSPC", "level", "D", "index", "Yahoo Finance", us_close=True),
    Spec("nasdaq_close", "yf", "^IXIC", "level", "D", "index", "Yahoo Finance", us_close=True),
    Spec("dow_close", "yf", "^DJI", "level", "D", "index", "Yahoo Finance", us_close=True),
    Spec("rut_close", "yf", "^RUT", "level", "D", "index", "Yahoo Finance", us_close=True),
    Spec("gold_usd", "yf", "GC=F", "level", "D", "usd_oz", "Yahoo Finance",
         "front-month COMEX futures settle, not London spot", settled_only=True, revisable_days=7),

    # ---- Daily rates / FX / vol / oil (FRED) ----
    Spec("ust10y_pct", "fred", "DGS10", "level", "D", "pct", "FRED (Treasury H.15)"),
    Spec("vix_close", "fred", "VIXCLS", "level", "D", "index", "FRED (Cboe)",
         revisable_days=7),   # FRED restated Nov 30-Dec 2 by 0.1-0.2 points days later
    Spec("usdjpy", "fred", "DEXJPUS", "level", "D", "jpy", "FRED (Fed H.10)",
         "H.10 noon NY rate; differs from intraday quotes"),
    Spec("brent_usd", "fred", "DCOILBRENTEU", "level", "D", "usd_bbl", "FRED (EIA)"),
    Spec("wti_usd", "fred", "DCOILWTICO", "level", "D", "usd_bbl", "FRED (EIA)"),
    Spec("gasoline_usd_gal", "fred", "GASREGW", "level", "D", "usd_gal", "FRED (EIA)",
         "weekly national regular average, dated to the Monday"),

    # ---- Policy rates (event rows on change dates only) ----
    Spec("fed_funds_lower_pct", "fred", "DFEDTARL", "changes", "event", "pct", "FRED (Federal Reserve)"),
    Spec("fed_funds_upper_pct", "fred", "DFEDTARU", "changes", "event", "pct", "FRED (Federal Reserve)"),

    # ---- Monthly macro (FRED mirrors BLS / BEA) ----
    # Headline YoY uses the NSA index (that is what BLS publishes); MoM uses SA.
    Spec("cpi_yoy_pct", "fred", "CPIAUCNS", "yoy", "M", "pct", "BLS via FRED"),
    Spec("core_cpi_yoy_pct", "fred", "CPILFENS", "yoy", "M", "pct", "BLS via FRED"),
    Spec("cpi_mom_pct", "fred", "CPIAUCSL", "mom", "M", "pct", "BLS via FRED"),
    Spec("core_cpi_mom_pct", "fred", "CPILFESL", "mom", "M", "pct", "BLS via FRED"),
    Spec("core_pce_yoy_pct", "fred", "PCEPILFE", "yoy", "M", "pct", "BEA via FRED"),
    Spec("pce_yoy_pct", "fred", "PCEPI", "yoy", "M", "pct", "BEA via FRED"),
    Spec("payrolls_k", "fred", "PAYEMS", "diff", "M", "thousands", "BLS via FRED"),
    Spec("unemployment_pct", "fred", "UNRATE", "level", "M", "pct", "BLS via FRED"),
    Spec("participation_pct", "fred", "CIVPART", "level", "M", "pct", "BLS via FRED"),
    Spec("ahe_yoy_pct", "fred", "CES0500000003", "yoy", "M", "pct", "BLS via FRED"),

    # ---- Crowd mood (regional Fed spreadsheets) ----
    Spec("mood_infl_exp_1y_pct", "nyfed",
         "Inflation expectations|Median one-year ahead expected inflation rate",
         "level", "M", "pct", "NY Fed SCE"),
    Spec("mood_infl_exp_3y_pct", "nyfed",
         "Inflation expectations|Median three-year ahead expected inflation rate",
         "level", "M", "pct", "NY Fed SCE"),
    Spec("mood_job_loss_prob_pct", "nyfed",
         "Job separation expectation|Mean probability of losing a job",
         "level", "M", "pct", "NY Fed SCE", "chance of losing one's job in the next 12 months"),
    Spec("mood_news_index", "sffed", "News Sentiment", "level", "D", "index",
         "SF Fed News Sentiment", "weekly reading, dated to the Sunday; above 0 is positive",
         revisable_days=21),  # SF Fed restates recent weeks: Dec 13 and Dec 20, 2026 moved 0.05 -> 0.06 by Dec 28

    # ---- Market-implied policy rate (Atlanta Fed, from CME SOFR options) ----
    Spec("mkt_hike_prob_pct", "atlfed", "next|Prob: hike", "level", "D", "pct",
         "Atlanta Fed MPT (CME options)"),
    # Fixed contract, so readings stay comparable with end-2027 forecasts. Add Dec 2028 next year.
    Spec("mkt_rate_dec2027_pct", "atlfed", "2027-12-15|Rate: mean", "level", "D", "pct",
         "Atlanta Fed MPT (CME options)"),
]

# Human-readable pages a reader can open to check a value (the `url` column), by provider.
# Download links (spreadsheets, the FRED API) are not citations, so each provider maps to its page.
PAGES = {
    "nyfed": "https://www.newyorkfed.org/microeconomics/sce",
    "sffed": "https://www.frbsf.org/research-and-insights/data-and-indicators/daily-news-sentiment-index/",
    "atlfed": "https://www.atlantafed.org/cenfis/market-probability-tracker",
}


def cite_url(spec):
    """The citation for a row this spec produced."""
    if spec.provider == "fred":
        return "https://fred.stlouisfed.org/series/" + spec.series
    if spec.provider == "yf":
        return "https://finance.yahoo.com/quote/" + quote(spec.series, safe="") + "/history/"
    return PAGES[spec.provider]


# Series that need extra history to compute (months of lookback beyond the window).
EXTRA_MONTHS = {"yoy": 13, "mom": 2, "diff": 2}
