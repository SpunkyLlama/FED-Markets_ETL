# Dashboard

`index.html` is the source of the Market Briefing dashboard, published as a Claude Artifact
(type "Data"). The Artifact reads attached copies of `../data/market-briefing-data.csv` (dataset
`briefing`), `../data/policy-views.csv` (dataset `policy`) and `../data/citations.csv` (dataset
`citations`), and parses and computes everything in the page: no network calls.

## Refreshing

An Artifact page cannot fetch from GitHub, so it does not update on its own. After the weekday
Actions job commits new data, the attached CSVs must be re-uploaded to the Artifact (say
"update report" in a Claude session). The page then redraws from the new file.

## Notes

- Six KPIs in the order the handoff specifies; every figure shows an as-of date, and deltas name
  the verified reference date.
- Rows tagged `unverified` or `estimate` carry a pill. Rows with revision or correction notes feed the
  corrections box automatically.
- Design spec was not available when this was built; layout follows `briefing_session_handoff.md`.
  Reconcile against `market-briefing-design-spec.md` when it is attached.
- **Mood & views tab.** "Does the mood match the data?" compares the change in the NY Fed survey with
  the change in the official figure for the same month (`mood_vs_data` calc). Moves under 1 point
  (jobs) or 0.2 (inflation) are noise; only opposite moves count as disagreement, and only then does
  a line appear in The read. Research views drop off 90 days after they were published, counted from
  the newest market data.
- **Citations.** Each KPI names its source with a link and a note number. The footer's "Notes and
  bibliography" section numbers one Chicago note per figure and lists an alphabetical bibliography,
  built from the `citations` dataset. A figure whose row has no `url` shows its source name followed by "(no link)".
- The NY Fed credit line under that tab is a licence condition. Keep it while `mood_*` series show.
