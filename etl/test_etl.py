"""Offline tests: python -m unittest discover -s etl -t . -v"""
import datetime as dt
import io
import unittest

from etl import core, fetch, files


def row(date, metric, value, quality="verified", freq="D", source="x", note=""):
    return dict(obs_date=date, freq=freq, metric=metric, value=str(value), unit="u",
                quality=quality, source=source, edition="2026-10-23", note=note)


def obs(date, metric, value, freq="D", source="API"):
    return core.Obs(date, freq, metric, value, "u", source)


class Transforms(unittest.TestCase):
    def test_yoy_and_mom(self):
        pts = {"2025-09-01": 100.0, "2025-10-01": 101.0, "2026-09-01": 103.7, "2026-10-01": 104.1}
        self.assertEqual(core.transform_monthly(pts, "yoy")["2026-09-01"], 3.7)
        self.assertEqual(core.transform_monthly(pts, "mom")["2026-10-01"], 0.4)

    def test_missing_base_month_yields_nothing(self):
        # Oct 2025 was never collected (shutdown): Oct 2026 YoY must be absent, not guessed.
        pts = {"2025-09-01": 100.0, "2026-09-01": 103.7, "2026-10-01": 104.1}
        out = core.transform_monthly(pts, "yoy")
        self.assertIn("2026-09-01", out)
        self.assertNotIn("2026-10-01", out)

    def test_payrolls_diff(self):
        pts = {"2026-09-01": 159000.0, "2026-10-01": 159165.0}
        self.assertEqual(core.transform_monthly(pts, "diff")["2026-10-01"], 165.0)

    def test_a_value_that_rounds_to_zero_has_no_minus_sign(self):
        self.assertEqual([core.fmt(v) for v in (-0.0, -0.00001, 0.0, -0.05)], ["0", "0", "0", "-0.05"])

    def test_change_points(self):
        d = {"2026-09-15": 3.5, "2026-09-16": 3.75, "2026-09-17": 3.75, "2026-10-28": 3.75}
        self.assertEqual(core.change_points(d), {"2026-09-15": 3.5, "2026-09-16": 3.75})


class Reconcile(unittest.TestCase):
    def test_new_row_appended_verified(self):
        rows, rep = core.reconcile([], [obs("2026-11-12", "ust10y_pct", 4.9)], "2026-11-14")
        self.assertEqual(rows[0]["quality"], "verified")
        self.assertEqual(rows[0]["edition"], "2026-11-14")
        self.assertEqual(len(rep.added), 1)

    def test_unverified_same_value_upgraded(self):
        rows = [row("2026-11-10", "vix_close", 19.63, quality="unverified")]
        rows, rep = core.reconcile(rows, [obs("2026-11-10", "vix_close", 19.63)], "2026-11-14")
        self.assertEqual(rows[0]["quality"], "verified")
        self.assertEqual(len(rep.upgraded), 1)

    def test_estimate_replaced_by_official(self):
        rows = [row("2026-09-01", "core_pce_yoy_pct", 3.1, quality="estimate", freq="M")]
        rows, rep = core.reconcile(rows, [obs("2026-09-01", "core_pce_yoy_pct", 3.1, "M")], "2026-11-14")
        self.assertEqual(rows[0]["quality"], "verified")

    def test_monthly_revision_replaces_and_keeps_old_in_note(self):
        rows = [row("2026-09-01", "payrolls_k", 29, freq="M")]
        rows, rep = core.reconcile(rows, [obs("2026-09-01", "payrolls_k", 60, "M")], "2026-11-14")
        self.assertEqual(rows[0]["value"], "60")
        self.assertIn("revised from 29", rows[0]["note"])
        self.assertEqual(len(rep.revised), 1)

    def test_verified_daily_disagreement_is_conflict_not_overwrite(self):
        rows = [row("2026-10-15", "gold_usd", 4198)]
        rows, rep = core.reconcile(rows, [obs("2026-10-15", "gold_usd", 4210.3, source="Yahoo")], "2026-11-14")
        self.assertEqual(rows[0]["value"], "4198")
        self.assertEqual(len(rep.conflicts), 1)

    def _gold(self, value, source="Yahoo Finance", days=7):
        return core.Obs("2026-12-04", "D", "gold_usd", value, "usd_oz", source, "", days)

    def test_revisable_series_updates_in_place_without_a_conflict(self):
        rows = [row("2026-12-04", "gold_usd", 3820.1, source="Yahoo Finance")]
        rows, rep = core.reconcile(rows, [self._gold(3783.3)], "2026-12-08")
        self.assertEqual(rows[0]["value"], "3783.3")
        self.assertEqual(rows[0]["quality"], "verified")
        self.assertIn("settle updated from 3820.1 on 2026-12-08", rows[0]["note"])
        self.assertNotRegex(rows[0]["note"], r"(?i)revised|corrected")  # keeps routine updates off the dashboard fixes list
        self.assertEqual((len(rep.updated), len(rep.conflicts)), (1, 0))

    def test_revisable_series_is_still_a_conflict_when_old_or_other_source(self):
        old = [row("2026-12-04", "gold_usd", 3820.1, source="Yahoo Finance")]
        _, rep = core.reconcile(old, [self._gold(3783.3)], "2026-12-20")        # 16 days old
        self.assertEqual((len(rep.updated), len(rep.conflicts)), (0, 1))
        other = [row("2026-12-04", "gold_usd", 3820.1, source="CME (read by hand)")]
        _, rep = core.reconcile(other, [self._gold(3783.3)], "2026-12-08")      # different source
        self.assertEqual((len(rep.updated), len(rep.conflicts)), (0, 1))
        self.assertEqual(other[0]["value"], "3820.1")

    def test_only_the_series_with_evidence_of_restatements_are_revisable(self):
        from etl.series import SPECS
        self.assertEqual({s.metric for s in SPECS if s.revisable_days}, {"gold_usd", "vix_close", "mood_news_index"})

    def test_series_without_the_flag_keep_the_conflict_rule(self):
        rows = [row("2026-12-04", "spx_close", 7297.07, source="Yahoo Finance")]
        o = core.Obs("2026-12-04", "D", "spx_close", 7300.0, "index", "Yahoo Finance")
        rows, rep = core.reconcile(rows, [o], "2026-12-08")
        self.assertEqual((rows[0]["value"], len(rep.conflicts)), ("7297.07", 1))

    def test_unverified_daily_wrong_value_corrected(self):
        rows = [row("2026-08-11", "vix_close", 15.28, quality="unverified")]
        rows, rep = core.reconcile(rows, [obs("2026-08-11", "vix_close", 16.1)], "2026-11-14")
        self.assertEqual(rows[0]["value"], "16.1")
        self.assertIn("corrected from 15.28", rows[0]["note"])
        self.assertEqual(len(rep.corrected), 1)

    def test_rounding_noise_is_not_a_change(self):
        rows = [row("2026-10-20", "spx_close", 7712.57)]
        rows, rep = core.reconcile(rows, [obs("2026-10-20", "spx_close", 7712.5712)], "2026-11-14")
        self.assertEqual(rep.summary(), dict(added=0, upgraded=0, revised=0, corrected=0, updated=0, conflicts=0))

    def test_never_deletes_and_untouched_metrics_survive(self):
        rows = [row("2026-10-18", "fomc_hike_odds_pct", 74, note="Dec 8-9 meeting")]
        rows, rep = core.reconcile(rows, [obs("2026-11-12", "ust10y_pct", 4.9)], "2026-11-14")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["value"], "74")

    def test_idempotent(self):
        rows, _ = core.reconcile([], [obs("2026-11-12", "ust10y_pct", 4.9)], "2026-11-14")
        rows, rep = core.reconcile(rows, [obs("2026-11-12", "ust10y_pct", 4.9)], "2026-11-15")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rep.summary()["added"], 0)


class Redaction(unittest.TestCase):
    def test_api_key_never_reaches_errors(self):
        def boom(series, key, start):
            raise RuntimeError("400 for url: https://api.stlouisfed.org/x?series_id=A&api_key=SECRET123&file_type=json")
        _, errors = fetch.collect(dt.date(2026, 11, 14), 10, "SECRET123", {}, fred=boom, yf=lambda t, s: {})
        self.assertTrue(errors)
        self.assertFalse(any("SECRET123" in e for e in errors))
        self.assertTrue(any("api_key=REDACTED" in e for e in errors))

    def test_api_key_is_removed_in_any_form(self):
        def boom(series, key, start):
            raise RuntimeError("bad header {'X-Key': 'SECRET123'}")
        _, errors = fetch.collect(dt.date(2026, 11, 14), 10, "SECRET123", {}, fred=boom, yf=lambda t, s: {})
        self.assertTrue(errors)
        self.assertFalse(any("SECRET123" in e for e in errors))


class UnfinishedSession(unittest.TestCase):
    BARS = {"2025-12-31": 100.0, "2026-12-22": 110.0, "2026-12-23": 120.0}

    def collect(self, now):
        obs_, errors = fetch.collect(now.date(), 10, None, {}, yf=lambda t, s: self.BARS,
                                     providers={"yf"}, now=now)
        self.assertEqual(errors, [])
        return {(o.metric, o.obs_date): o.value for o in obs_}

    def test_midsession_run_skips_todays_index_bar(self):
        got = self.collect(dt.datetime(2026, 12, 23, 14, 43, tzinfo=dt.timezone.utc))   # 09:43 New York
        for m in ("spx_close", "nasdaq_close", "dow_close", "rut_close"):
            self.assertIn((m, "2026-12-22"), got)
            self.assertNotIn((m, "2026-12-23"), got)
        self.assertEqual(got[("spx_ytd_pct", "2026-12-22")], 10.0)
        self.assertNotIn(("spx_ytd_pct", "2026-12-23"), got)

    def test_scheduled_run_keeps_todays_close(self):
        for now in (dt.datetime(2026, 12, 23, 22, 30, tzinfo=dt.timezone.utc),
                    dt.datetime(2026, 12, 24, 2, 46, tzinfo=dt.timezone.utc)):   # GitHub often starts late
            got = self.collect(now)
            self.assertEqual(got[("spx_close", "2026-12-23")], 120.0)
            self.assertEqual(got[("spx_ytd_pct", "2026-12-23")], 20.0)

    def test_cutoff_follows_daylight_saving(self):
        def last(*a):
            return fetch.last_us_close(dt.datetime(*a, tzinfo=dt.timezone.utc)).isoformat()
        self.assertEqual(last(2026, 7, 15, 20, 29), "2026-07-14")    # 16:29 in summer
        self.assertEqual(last(2026, 7, 15, 20, 30), "2026-07-15")
        self.assertEqual(last(2026, 12, 23, 21, 29), "2026-12-22")   # 16:29 in winter
        self.assertEqual(last(2026, 12, 23, 21, 30), "2026-12-23")


class Collect(unittest.TestCase):
    """Drive collect() with fake fetchers: no network."""

    def test_end_to_end_with_fakes(self):
        today = dt.date(2026, 11, 14)

        def fake_fred(series, key, start):
            if series == "CPIAUCNS":
                return {"2025-09-01": 100.0, "2026-09-01": 103.7}
            if series == "DGS10":
                return {"2026-11-10": 4.98, "2026-11-11": 4.95}
            if series == "DFEDTARL":
                return {"2026-09-15": 3.5, "2026-09-16": 3.75, "2026-09-17": 3.75}
            raise RuntimeError("no fixture for " + series)

        def fake_yf(ticker, start):
            if ticker == "^GSPC":
                return {"2025-12-31": 6800.0, "2026-11-10": 7520.93, "2026-11-11": 7619.38}
            return {}

        # Fed lower-bound already stored through 2026-09-16 -> no new change event.
        obs_, errors = fetch.collect(today, 10, "k", {"fed_funds_lower_pct": "2026-09-16"},
                                     fred=fake_fred, yf=fake_yf)
        by = {(o.metric, o.obs_date): o.value for o in obs_}
        self.assertEqual(by[("ust10y_pct", "2026-11-10")], 4.98)
        self.assertEqual(by[("spx_close", "2026-11-11")], 7619.38)
        self.assertEqual(by[("spx_ytd_pct", "2026-11-11")], 12.0)       # 7619.38/6800 - 1
        self.assertEqual(by[("cpi_yoy_pct", "2026-09-01")], 3.7)
        self.assertFalse(any(m == "fed_funds_lower_pct" for m, _ in by))
        self.assertTrue(errors)  # series without fixtures were reported, not fatal

    def test_effective_date_of_a_stored_decision_is_not_a_new_event(self):
        # Dec 9 hike stored from the statement; FRED dates it Dec 10 (effective date).
        today = dt.date(2026, 12, 12)

        def fake_fred(series, key, start):
            if series == "DFEDTARL":
                return {"2026-12-09": 3.75, "2026-12-10": 4.0, "2026-12-11": 4.0}
            raise RuntimeError("no fixture")

        obs_, _ = fetch.collect(today, 10, "k", {"fed_funds_lower_pct": "2026-12-09"},
                                fred=fake_fred, yf=lambda t, s: {},
                                last_values={"fed_funds_lower_pct": "4"})
        self.assertFalse(any(o.metric == "fed_funds_lower_pct" for o in obs_))

        # A real later move still comes through.
        def fake_fred2(series, key, start):
            if series == "DFEDTARL":
                return {"2026-12-10": 4.0, "2027-01-28": 4.25}
            raise RuntimeError("no fixture")

        obs_, _ = fetch.collect(dt.date(2027, 1, 29), 10, "k", {"fed_funds_lower_pct": "2026-12-09"},
                                fred=fake_fred2, yf=lambda t, s: {},
                                last_values={"fed_funds_lower_pct": "4"})
        self.assertEqual([(o.obs_date, o.value) for o in obs_ if o.metric == "fed_funds_lower_pct"],
                         [("2027-01-28", 4.25)])

    def test_ytd_at_the_year_turn_keeps_the_full_year_figure(self):
        # Run on Jan 1, 2027 before any January close: Dec 30 and Dec 31 are measured
        # against the 2025 year-end, and no 2027 figure is made.
        today = dt.date(2027, 1, 1)

        def fake_yf(ticker, start):
            if ticker == "^GSPC":
                self.assertLessEqual(start, "2025-12-31")
                return {"2025-12-31": 6800.0, "2026-12-30": 7331.44, "2026-12-31": 7265.61}
            return {}

        obs_, _ = fetch.collect(today, 10, "k", {}, fred=lambda *a: {}, yf=fake_yf)
        ytd = {(o.obs_date, o.value, o.note) for o in obs_ if o.metric == "spx_ytd_pct"}
        self.assertEqual(ytd, {("2026-12-30", 7.8, "vs 2025-12-31 close"),
                               ("2026-12-31", 6.8, "vs 2025-12-31 close")})

    def test_monthly_level_series_survive_the_daily_window(self):
        # Nov jobs report lands Dec 4; Nov 1 is >10 days back, but must not be dropped.
        today = dt.date(2026, 12, 4)
        fake = {"UNRATE": {"2026-10-01": 4.1, "2026-11-01": 4.3},
                "CIVPART": {"2026-11-01": 61.6}}
        obs_, _ = fetch.collect(today, 10, "k", {},
                                fred=lambda s, k, start: fake.get(s, {}), yf=lambda t, s: {})
        by = {(o.metric, o.obs_date): o.value for o in obs_}
        self.assertEqual(by[("unemployment_pct", "2026-11-01")], 4.3)
        self.assertEqual(by[("unemployment_pct", "2026-10-01")], 4.1)
        self.assertEqual(by[("participation_pct", "2026-11-01")], 61.6)

    def test_daily_series_still_use_the_daily_window(self):
        today = dt.date(2026, 12, 4)
        fake = {"DGS10": {"2026-11-10": 4.98, "2026-12-03": 5.08}}
        obs_, _ = fetch.collect(today, 10, "k", {},
                                fred=lambda s, k, start: fake.get(s, {}), yf=lambda t, s: {})
        days = {o.obs_date for o in obs_ if o.metric == "ust10y_pct"}
        self.assertEqual(days, {"2026-12-03"})

    def test_gold_today_bar_is_dropped_but_other_daily_series_keep_theirs(self):
        # A morning run sees a partial gold bar for today: it must not be stored as a verified close.
        today = dt.date(2026, 12, 8)
        bars = {"GC=F": {"2026-12-07": 3784.8, "2026-12-08": 3803.8},
                "^DJI": {"2026-12-07": 50420.61, "2026-12-08": 50500.0}}
        obs_, _ = fetch.collect(today, 10, "k", {}, fred=lambda s, k, start: {},
                                yf=lambda t, start: bars.get(t, {}))
        gold = {o.obs_date for o in obs_ if o.metric == "gold_usd"}
        dow = {o.obs_date for o in obs_ if o.metric == "dow_close"}
        self.assertEqual(gold, {"2026-12-07"})
        self.assertEqual(dow, {"2026-12-07", "2026-12-08"})


def workbook(sheet, rows):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class Spreadsheets(unittest.TestCase):
    """Parsers for the regional Fed files, on small workbooks laid out like the real ones."""

    SCE = [["Source: SCE"], ["Inflation expectations"], [],
           [None, "Median one-year", "Median three-year"],
           [202609, 3.9027, 3.2503], [202610, 3.9144, 3.2880], ["202611", 3.4896, 3.1878]]

    def mpt(self):
        def r(d, w, f, v, t="400bps - 425bps"):
            return [d, dt.datetime.fromisoformat(w), t, f, v]
        return workbook("DATA", [
            ["date", "reference_start", "target_range", "field", "value"],
            r("2026-12-21", "2027-06-16", "Prob: hike", "  86.82"),
            r("2026-12-21", "2027-03-17", "Prob: hike", "  94.20"),
            r("2026-12-21", "2026-12-16", "Prob: hike", "  11.00"),   # window already running
            r("2026-12-21", "2027-03-17", "Prob: cut", "   2.45"),
            r("2026-12-21", "2027-12-15", "Rate: mean", " 474.96"),
            r("2026-12-21", "2027-03-17", "Rate: mean", " 462.46"),
            r("2026-12-01", "2027-03-17", "Prob: hike", "  90.00")])

    def test_nyfed_reads_the_column_by_header_and_dates_to_the_first(self):
        blob = workbook("Inflation expectations", self.SCE)
        out = files.parse_nyfed(blob, "Inflation expectations|Median three-year", "2026-10-01")
        self.assertEqual({d: v for d, (v, _) in out.items()}, {"2026-10-01": 3.3, "2026-11-01": 3.2})

    def test_a_missing_column_or_field_raises_instead_of_reading_another(self):
        with self.assertRaises(ValueError):
            files.parse_nyfed(workbook("S", self.SCE), "S|Median five-year", "2026-01-01")
        with self.assertRaises(ValueError):
            files.parse_atlfed(self.mpt(), "next|Prob: raise", "2026-01-01")
        with self.assertRaises(ValueError):
            files.parse_sffed(workbook("Data", [["date", "Index"]]), "News Sentiment", "2026-01-01")

    def test_sffed_keeps_sundays_only(self):
        rows = [["date", "News Sentiment"]] + [[dt.datetime(2026, 12, d), d / 100 + 0.001] for d in range(12, 22)]
        out = files.parse_sffed(workbook("Data", rows), "News Sentiment", "2026-12-14")
        self.assertEqual({d: v for d, (v, _) in out.items()}, {"2026-12-20": 0.2})

    def test_atlfed_next_window_is_the_first_one_not_yet_started(self):
        out = files.parse_atlfed(self.mpt(), "next|Prob: hike", "2026-12-15")
        self.assertEqual(list(out), ["2026-12-21"])
        value, note = out["2026-12-21"]
        self.assertEqual(value, 94.2)
        self.assertIn("from 2027-03-17", note)
        self.assertIn("4.00-4.25%", note)

    def test_atlfed_fixed_window_rate_is_in_percent(self):
        out = files.parse_atlfed(self.mpt(), "2027-12-15|Rate: mean", "2026-12-15")
        self.assertEqual(out["2026-12-21"][0], 4.75)

    def test_collect_carries_values_and_notes_and_survives_a_dead_source(self):
        def sheets(provider, series, start):
            if provider == "sffed":
                raise RuntimeError("403")
            if provider == "nyfed":
                return {"2026-11-01": (3.5, "")}
            return {"2026-12-21": (94.2, "window note")}
        obs_, errors = fetch.collect(dt.date(2026, 12, 22), 10, None, {}, sheets=sheets,
                                     providers={"nyfed", "sffed", "atlfed"})
        by = {o.metric: o for o in obs_}
        self.assertEqual(by["mood_infl_exp_1y_pct"].obs_date, "2026-11-01")   # month window, not 10 days
        self.assertEqual(by["mkt_hike_prob_pct"].note, "window note")
        self.assertIn("next 12 months", by["mood_job_loss_prob_pct"].note)    # falls back to the spec note
        self.assertEqual(len(errors), 1)
        self.assertNotIn("mood_news_index", by)

    def download(self, url, *chunks):
        from unittest import mock
        page = mock.MagicMock()
        page.__enter__.return_value = page
        page.__exit__.return_value = False   # let exceptions out, as requests does
        page.iter_content.return_value = iter(chunks)
        with mock.patch.dict("sys.modules", requests=mock.Mock(get=lambda *a, **k: page)):
            return files._download(url)

    def test_a_block_page_is_not_parsed_as_a_spreadsheet(self):
        with self.assertRaisesRegex(ValueError, "not a spreadsheet"):
            self.download("https://example.test/a.xlsx", b"<html>Access Denied</html>")

    def test_download_joins_chunks_and_stops_at_the_size_limit(self):
        from unittest import mock
        self.assertEqual(self.download("https://example.test/b.xlsx", b"P", b"K12"), b"PK12")
        with mock.patch.object(files, "MAX_BYTES", 3):
            with self.assertRaisesRegex(ValueError, "over 3 bytes"):
                self.download("https://example.test/c.xlsx", b"PK", b"12")


if __name__ == "__main__":
    unittest.main()


class Citations(unittest.TestCase):
    def test_new_rows_carry_the_url_and_old_files_load_blank(self):
        o = core.Obs("2026-12-04", "D", "spx_close", 7300.0, "index", "Yahoo Finance", url="https://example.test/spx")
        rows, _ = core.reconcile([row("2026-12-03", "spx_close", 7290)], [o], "2026-12-05")
        self.assertEqual(rows[-1]["url"], "https://example.test/spx")
        import os, tempfile
        p = os.path.join(tempfile.mkdtemp(), "old.csv")
        with open(p, "w") as f:
            f.write("obs_date,freq,metric,value,unit,quality,source,edition,note\n"
                    "2026-12-03,D,spx_close,7290,index,verified,x,2026-12-05,\n")
        self.assertEqual(core.load_csv(p)[0]["url"], "")

    def test_upgrade_takes_the_feeds_url_and_keeps_a_recorded_one_when_none_is_given(self):
        r = row("2026-12-03", "spx_close", 7290, quality="unverified")
        r["url"] = "https://example.test/recap"
        rows, _ = core.reconcile([dict(r)], [obs("2026-12-03", "spx_close", 7290)], "2026-12-05")
        self.assertEqual(rows[0]["url"], "https://example.test/recap")
        o = core.Obs("2026-12-03", "D", "spx_close", 7290, "u", "API", url="https://example.test/feed")
        rows, _ = core.reconcile([dict(r)], [o], "2026-12-05")
        self.assertEqual(rows[0]["url"], "https://example.test/feed")

    def test_every_spec_has_a_citation_page(self):
        from etl import series
        for s in series.SPECS:
            self.assertTrue(series.cite_url(s).startswith("https://"), s.metric)
        spx = next(s for s in series.SPECS if s.metric == "spx_close")
        self.assertEqual(series.cite_url(spx), "https://finance.yahoo.com/quote/%5EGSPC/history/")

    def test_backfill_fills_blanks_only_and_skips_unread_manual_rows(self):
        from etl import cite
        rows = [row("2026-12-03", "ust10y_pct", 4.1, source="FRED (Treasury H.15)"),
                row("2026-12-09", "fed_funds_upper_pct", 4.25, freq="event", source="Federal Reserve"),
                row("2026-10-20", "spx_close", 7712.57, source="AP index recap"),
                dict(row("2026-12-04", "ust10y_pct", 4.2, source="FRED (Treasury H.15)"), url="https://kept.test")]
        self.assertEqual(cite.backfill(rows), 2)
        self.assertEqual(rows[0]["url"], "https://fred.stlouisfed.org/series/DGS10")
        self.assertIn("monetary20261209a.htm", rows[1]["url"])
        self.assertEqual(rows[2].get("url", ""), "")
        self.assertEqual(rows[3]["url"], "https://kept.test")

    def test_save_writes_the_url_column_last(self):
        import os, tempfile
        p = os.path.join(tempfile.mkdtemp(), "d.csv")
        core.save_csv(p, [row("2026-12-03", "spx_close", 7290)])
        with open(p) as f:
            self.assertTrue(f.readline().strip().endswith(",note,url"))
        self.assertEqual(core.load_csv(p)[0]["url"], "")


class ChicagoRegistry(unittest.TestCase):
    def test_problems_flags_missing_and_malformed_entries(self):
        from etl import cite
        rows = [dict(url="https://a.test"), dict(url="https://b.test"), dict(url="")]
        cits = [dict(url="https://a.test", author="A", title="T", container="", kind="dataset", published=""),
                dict(url="https://a.test", author="", title="T", container="", kind="blog", published="")]
        out = cite.problems(rows, cits)
        self.assertIn("no citation entry for https://b.test", out)
        self.assertTrue(any("duplicate" in p for p in out))
        self.assertTrue(any("author and title" in p for p in out))
        self.assertTrue(any("kind" in p for p in out))

    def test_every_fetched_series_has_a_registry_entry(self):
        # The job adds rows with these urls, so a new spec without an entry would show an unformatted source.
        import csv as _csv
        from etl import series
        with open("data/citations.csv", newline="", encoding="utf-8") as f:
            urls = {r["url"] for r in _csv.DictReader(f)}
        for s in series.SPECS:
            self.assertIn(series.cite_url(s), urls, s.metric)
