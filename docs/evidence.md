# Rules of evidence

Owner: Sayem. Every claim we make to the judges has an entry here that someone else can repeat.

Use this shape for each entry:

| Field | What to write |
|---|---|
| Claim | One sentence |
| Environment | Laptop, OS, Python and Node versions, commit hash |
| Workload | Which scenario file, which reading, which seed |
| Steps | The exact commands or clicks |
| Expected | The value from the statement or the acceptance file |
| Observed | What we saw, with the number |
| Logs | Where the output is kept |
| Limitations | What this does not show |

Every result on screen also carries an honesty label: **implemented**, **simulated**, **measured** or **proposed**.

## Entries

### The user-visible indicator matches the acceptance file for every Part I scenario

- **Environment:** any laptop with the repo set up (`make setup`).
- **Workload:** `fixtures/scenario-[A-H].compact.json` and `fixtures/corrected/`, seed 20261203.
- **Steps:** `make scorecard`
- **Expected:** the counts in `vendor/pset/tests/acceptance/cases-part1.json`.
- **Observed:** every implemented check passes. The command prints each one.
- **Limitations:** this covers the request route only. Burn tiers, attribution and everything after are not checked yet.
