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

## Current state (Dec 23, 2026)
Version numbers, figures and the calendar are kept in one place: `docs/market-briefing-session-handoff.md`, under "Current Artifact versions", "State" and "Calendar".
- **Just finished:** the Mood & views work (PRs #32–#34): crowd mood and options data in the weekday job, the policy views file, and the dashboard tab.
- **Artifact:** equal to `main` once PR #35 is merged. It is public. Another Claude session also writes it, so re-read and pin versions.
- **Checks:** `python -m unittest discover -s etl -t .` (35 pass) and `python -m etl.views` (13 rows, 13 current). The Artifact's own check has never run.

## Open questions
- Does the dashboard look right on James's screen?
- January FOMC odds: none stored, and no readable source.
- Sep PCE 3.6 vs 3.7: unresolved.

## Next steps
1. Review the next `data-refresh` PR; don't merge it. Then re-upload the data.
2. Around Dec 30, read the FOMC minutes, then the NY Fed December survey, and add its rows to `policy-views.csv`.
3. After Jan 4, look for a newer PIIE view.
4. After Jan 26–27, replace the hand-written Fed notes in the `fomc` tab.

## Preferences James has shown
- He merges PRs, or says "merge it". Never merge unasked.
- He wants blunt answers, an admission when Claude is wrong, verified facts, and each figure's source named.
- Lead each update with whatever contradicts the previous edition.
- Plain language, explained step by step when asked "how".
- Keep the footer line "Personal reference, not investment advice."
