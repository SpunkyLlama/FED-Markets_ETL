# Handoff: Market Briefing (FED-Markets_ETL)

## Goal
Keep James's markets-only briefing current. When he says "update report": review the bot's refresh PR, research the news half, then refresh the Artifact dashboard `https://claude.ai/artifact/W7cNQ46cAUzgVs7brW2qvJ` from `data/market-briefing-data.csv` in `SpunkyLlama/FED-Markets_ETL`. The full playbook is `docs/market-briefing-session-handoff.md`.

## Decisions made (and why)
- **Refresh job opens PRs.** `.github/workflows/refresh.yml` pushes `data-refresh` and opens a PR, because `main` requires PRs.
- **Merge commits, not squash.** Squash-merging #23 made the stacked #24 conflict.
- **Gold and VIX update in place.** A same-source value within 7 days replaces the stored row. Gold also skips the current day's bar, because Yahoo restates settles after the fact.
- **Consensus lives in row notes.** CPI rows carry `consensus X`, which the read parses to say match, beat or miss.
- **Snippets are labelled.** Figures seen only in search summaries are marked "search snippet, unverified", because bls.gov, bea.gov, FRED, CME and news sites can't be read from here.
- **Terminal dashboard design, with tabs.** James chose it.

## Current state
- **Repo:** `main` is at `3074f0f`, with no open PRs. Auto-delete of merged branches is on.
- **Artifact:** `datasets/briefing` v13 (blob `344be3170ead6915c5edbb1ea264cdc5`), `files/index.html` v31 (equal to `main`), `dash/look` v1. Another Claude session also writes these, so re-read and pin `if_version`.
- **Data:**
  - Nov CPI: headline 3.7% YoY and −0.1% MoM; core 2.9% YoY and 0.2% MoM, all in line.
  - S&P 500: 7,046.57 on Dec 10 (−2.9% that day, −9.9% from its record).
  - Fed funds: 4.00–4.25% since Dec 9.
  - 10-yr: 4.92%.
- **Checks:**
  - Tests: `python -m unittest discover -s etl -t .` (22 pass).
  - Node check of calcs: 28 metrics, 0 mismatches.
  - The Artifact's own `data/users/me/check` has never run.

## Open questions
- Does the Terminal dashboard look right on James's screen?
- January FOMC odds: none stored, and no readable source.
- Sep PCE 3.6 vs 3.7: unresolved.

## Next steps
1. Review the next `data-refresh` PR; don't merge it.
2. Dec 17–18 BOJ decision.
3. Around Dec 30, the FOMC minutes. After Jan 26–27, replace the hand-written Fed notes in the `fomc` tab.
4. Read `data/users/me/check` and `runs` once the page is opened.

## Preferences James has shown
- He merges PRs, or says "merge it". Never merge unasked.
- He wants blunt answers, an admission when Claude is wrong, verified facts, and each figure's source named.
- Lead each update with whatever contradicts the previous edition.
- Plain language, explained step by step when asked "how".
- Keep the footer line "Personal reference, not investment advice."