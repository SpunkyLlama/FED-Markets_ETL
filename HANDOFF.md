# Handoff: Market Briefing (FED-Markets_ETL)

## Goal
Keep James's markets-only briefing current. When he says "update report": review the bot's refresh PR, research the news half, then refresh the Artifact dashboard `https://claude.ai/artifact/W7cNQ46cAUzgVs7brW2qvJ` from `data/market-briefing-data.csv` and `data/policy-views.csv` in `SpunkyLlama/FED-Markets_ETL`. The full playbook is `docs/market-briefing-session-handoff.md`.

## Decisions made (and why)
- **Refresh job opens PRs.** `.github/workflows/refresh.yml` pushes `data-refresh` and opens a PR, because `main` requires PRs.
- **Merge commits, not squash.** Squash-merging #23 made the stacked #24 conflict.
- **Gold and VIX update in place.** A same-source value within 7 days replaces the stored row. Gold also skips the current day's bar, because Yahoo restates settles after the fact.
- **Consensus lives in row notes.** CPI rows carry `consensus X`, which the read parses to say match, beat or miss.
- **Snippets are labelled.** Figures seen only in search summaries are marked "search snippet, unverified", because bls.gov, bea.gov, FRED, CME and news sites can't be read from here.
- **Terminal dashboard design, with tabs.** James chose it.
- **Crowd mood means mood about the economy**, not stock picks. "Other policies" means the views of institutions and researchers beyond the Fed.
- **Fixed research roster** (PIIE, Brookings, EPI, AEI), so views aren't picked by opinion. They drop off after 90 days.
- **Citations in Chicago notes-and-bibliography style.** James asked for Chicago without naming a system; notes and bibliography fit the footer's source list. A new source needs a row in `data/citations.csv`.
- **Never guess a source link.** A blank `url` is honest; a made-up one is not.

## Current state (Dec 26, 2026)
Version numbers, figures and the calendar are kept in one place: `docs/market-briefing-session-handoff.md`, under "Current Artifact versions", "State" and "Calendar".
- **Just finished:** source citations (PRs #42 and #43, merged Dec 25 Central). Every CSV row has a `url`; the dashboard shows a linked source under each KPI and a Chicago notes-and-bibliography section in the footer, built from `data/citations.csv`. 81 older rows have no link because no page was recorded for them.
- **Before that (Dec 23-24):** the refresh job was split so the step that runs third-party packages has a read-only token, with hash-locked dependencies (#36); index closes are skipped until 16:30 New York time (#38), after a run stored mid-session Dec 23 prices (marked and corrected in #39 and #41).
- **Artifact:** equal to `main` at `71a4e10` (page v36). It is public. Scheduled Claude routines also write it ("Weekday market briefing refresh", weekdays 7:30 AM Central; "FOMC post-meeting recap", Thursdays 8 AM Central), so re-read and pin versions.
- **Checks:** `python -m unittest discover -s etl -t .` (47 pass), `python -m etl.views` (13 rows, 13 current), `python -m etl.cite --check` (OK). The Artifact's own check has never run.

## Open questions
- **Stale hike odds:** the newest `fomc_hike_odds_pct` row is 91.7% (Nov 13, for the Dec 8-9 meeting), a search snippet with no link. Do not show it as current. No January odds are stored, and CME can't be read from here. The Atlanta Fed `mkt_hike_prob_pct` (94.3% on Dec 23) is verified and linked, but it covers a 3-month window, not one meeting.
- An update to the `market-briefing` skill (manual rows must record their source page) is waiting for James's review.
- Does the dashboard look right on James's screen?
- Sep PCE 3.6 vs 3.7: unresolved.

## Next steps
1. Review the next `data-refresh` PR; don't merge it. Then re-upload the data (and `citations.csv` if it changed).
2. Around Dec 30, read the FOMC minutes, then the NY Fed December survey, and add its rows to `policy-views.csv`.
3. After Jan 4, look for a newer PIIE view.
4. After Jan 26-27, replace the hand-written Fed notes in the `fomc` tab.

## Preferences James has shown
- He merges PRs, or says "merge it". Never merge unasked.
- He wants blunt answers, an admission when Claude is wrong, verified facts, and each figure's source cited (Chicago style).
- Lead each update with whatever contradicts the previous edition.
- Plain language, explained step by step when asked "how".
- Keep the footer line "Personal reference, not investment advice."
