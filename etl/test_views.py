"""Offline tests for the policy-views checker."""
import datetime as dt
import unittest

from etl import views


def view(**kw):
    r = dict.fromkeys(views.COLS, "")
    r.update(as_of="2026-12-14", group="research", institution="AEI", person="A. Author", basis="argues",
             rate_view="hold", claim="A claim.", read="source", url="https://example.test/a", edition="2026-12-23")
    r.update(kw)
    return r


class Views(unittest.TestCase):
    def check(self, *rows):
        return views.problems(views.COLS, list(rows))

    def test_a_good_claim_and_a_good_figure_pass(self):
        fig = view(group="forecast", institution="CBO", person="", measure="fed_funds_pct",
                   horizon="Q2 2027", value="4.5", unit="pct", as_of="2026-12")
        self.assertEqual(self.check(view(), fig), [])

    def test_mistakes_are_named_with_their_line(self):
        for change, text in [
            (dict(rate_view="hawkish"), "rate_view"), (dict(read="seen"), "read is"),
            (dict(claim=" "), "claim is empty"), (dict(url=""), "url"),
            (dict(as_of="2026-12-24"), "after edition"), (dict(as_of="Dec 14"), "not a date"),
            (dict(as_of="2026-12"), "full date"), (dict(person=""), "named person"),
            (dict(value="4.5%", measure="m", horizon="h", unit="pct"), "not a number"),
            (dict(value="4.5"), "needs a measure"),
        ]:
            with self.subTest(text):
                out = self.check(view(**change))
                self.assertEqual(len(out), 1, out)
                self.assertIn("line 2", out[0])
                self.assertIn(text, out[0])

    def test_duplicates_and_a_wrong_header_are_caught(self):
        self.assertIn("duplicate", self.check(view(), view())[0])
        self.assertTrue(views.problems(["as_of"], []))

    def test_old_research_drops_off_but_a_forecast_stays_until_replaced(self):
        rows = [view(as_of="2026-10-06"),
                view(group="forecast", institution="OECD", as_of="2026-06-01"),
                view(group="forecast", institution="CBO", as_of="2026-02-01"),
                view(group="forecast", institution="CBO", as_of="2026-12-07")]
        live = views.current(rows, dt.date(2027, 1, 4))      # exactly 90 days: still shown
        self.assertEqual([(r["institution"], r["as_of"]) for r in live],
                         [("AEI", "2026-10-06"), ("OECD", "2026-06-01"), ("CBO", "2026-12-07")])
        live = views.current(rows, dt.date(2027, 1, 5))
        self.assertNotIn("AEI", [r["institution"] for r in live])


if __name__ == "__main__":
    unittest.main()
