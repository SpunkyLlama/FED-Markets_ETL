"""Spreadsheet sources published by regional Feds: crowd mood and market-implied rates.

Each parser takes the file's bytes and returns {YYYY-MM-DD: (value, note)}. Parsers find columns
by their header text and raise if it is gone, so a changed layout is reported in last_run.json
instead of silently storing the wrong column. No network in the parsers: they are unit-tested.

Terms: the NY Fed licence requires a credit line with any use of its survey data, and the Atlanta
Fed allows personal, non-commercial use with credit. Both credits are in the README.
"""
import datetime as dt
import functools
import io
import re

NYFED_URL = ("https://www.newyorkfed.org/medialibrary/interactives/sce/sce/downloads/data/"
             "frbny-sce-data.xlsx")
SFFED_URL = "https://www.frbsf.org/wp-content/uploads/news_sentiment_data.xlsx"
ATLFED_URL = ("https://www.atlantafed.org/-/media/Project/Atlanta/FRBA/Documents/research-and-data/"
              "data/market-probability-tracker/mpt_histdata.xlsx")


@functools.lru_cache(maxsize=None)
def _rows(blob, sheet):   # cached: the Atlanta sheet is 330k rows and feeds two metrics
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    ws = wb[sheet]
    ws.reset_dimensions()   # the Atlanta file declares a 1-row sheet; read what is really there
    return list(ws.iter_rows(values_only=True))


def _day(v):
    return v.strftime("%Y-%m-%d") if isinstance(v, (dt.date, dt.datetime)) else str(v)[:10]


# ---------- NY Fed Survey of Consumer Expectations (monthly) ----------
def parse_nyfed(blob, series, start):
    """series = 'sheet|column header'. Rounded to 1 decimal, as the NY Fed's release quotes it."""
    sheet, header = series.split("|")
    col, out = None, {}
    for r in _rows(blob, sheet):
        if col is None:
            col = next((i for i, c in enumerate(r) if str(c).strip() == header), None)
            continue
        ym = str(r[0] or "")
        if len(ym) == 6 and ym.isdigit() and r[col] is not None:
            d = "%s-%s-01" % (ym[:4], ym[4:])
            if d >= start:
                out[d] = (round(float(r[col]), 1), "")
    if col is None:
        raise ValueError("column not found: " + header)
    return out


# ---------- SF Fed Daily News Sentiment Index (daily, published weekly) ----------
def parse_sffed(blob, series, start):
    """Sundays only: the file is published weekly, and the index is a trailing average, so the
    days in between add rows without adding information. 2 decimals, as on the SF Fed's chart."""
    rows = iter(_rows(blob, "Data"))
    head = [str(c).strip() for c in next(rows)]
    d_col, v_col = head.index("date"), head.index(series)
    out = {}
    for r in rows:
        if r[d_col] is None or r[v_col] is None:
            continue
        d = _day(r[d_col])
        if d >= start and dt.date.fromisoformat(d).weekday() == 6:
            out[d] = (round(float(r[v_col]), 2), "")
    return out


# ---------- Atlanta Fed Market Probability Tracker (daily, from CME SOFR options) ----------
def parse_atlfed(blob, series, start):
    """series = 'window|field'. window is a contract's start date, or 'next' for the first
    3-month window that starts after the observation date. Rates are in basis points in the
    file and in percent here. The note names the window, since 'next' rolls every quarter."""
    window, name = series.split("|")
    rows = iter(_rows(blob, "DATA"))
    head = [str(c).strip() for c in next(rows)]
    d_col, w_col, t_col, f_col, v_col = (
        head.index(c) for c in ("date", "reference_start", "target_range", "field", "value"))
    best, seen = {}, False
    for r in rows:
        if r[d_col] is None or str(r[f_col]).strip() != name:
            continue
        seen = True
        d, w = _day(r[d_col]), _day(r[w_col])
        if d < start or (w <= d if window == "next" else w != window):
            continue
        if d not in best or w < best[d][0]:
            best[d] = (w, float(r[v_col]), str(r[t_col]).strip())
    if not seen:
        raise ValueError("field not found: " + name)
    out = {}
    for d, (w, v, target) in best.items():
        if name.startswith("Rate:"):
            out[d] = (round(v / 100, 2), "average rate over the 3 months from %s" % w)
        else:
            lo, hi = (int(x) / 100 for x in re.findall(r"\d+", target))
            out[d] = (round(v, 1), "average rate over the 3 months from %s, vs the %.2f-%.2f%% range"
                      % (w, lo, hi))
    return out


SOURCES = {"nyfed": (NYFED_URL, parse_nyfed), "sffed": (SFFED_URL, parse_sffed),
           "atlfed": (ATLFED_URL, parse_atlfed)}


MAX_BYTES = 200 * 1024 * 1024   # generous on purpose: only meant to stop a runaway download


@functools.lru_cache(maxsize=None)
def _download(url):   # cached: several metrics come from the same file
    import requests
    blob = bytearray()
    with requests.get(url, timeout=60, stream=True) as r:
        r.raise_for_status()
        for chunk in r.iter_content(1 << 16):
            blob += chunk
            if len(blob) > MAX_BYTES:
                raise ValueError("file is over %d bytes: %s" % (MAX_BYTES, url))
    if not blob.startswith(b"PK"):   # an .xlsx is a zip; a block page is HTML with status 200
        raise ValueError("not a spreadsheet: " + url)
    return bytes(blob)


def fetch_file(provider, series, start):
    url, parse = SOURCES[provider]
    return parse(_download(url), series, start)
