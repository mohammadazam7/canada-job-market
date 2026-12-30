# canada-job-market

A weekly pipeline and dashboard of the Canadian job market, built on two
public sources:

- **Job Bank open data** (Employment and Social Development Canada): every
  posting advertised on Canada's National Job Bank, published monthly on
  open.canada.ca with job title, NOC 2021 code, industry, city, province and
  wage.
- **Statistics Canada Job Vacancy and Wage Survey**: quarterly job vacancies
  and offered wages by occupation (table 14-10-0443-01) and by economic
  region (table 14-10-0398-01).

Planned: skills and roles in demand, salaries by city, growing and shrinking
occupations, a next-quarter forecast, and a public dashboard.

## Status

Early. Wage and occupation normalisation work now: every wage is turned into
hourly and annual figures (37.5 hours a week and 52 weeks a year unless the
posting says otherwise), and NOC 2021 codes are split into broad category
and TEER level. `ingest.load` appends one month of Job Bank postings to
DuckDB, keeps rows with a bad NOC code or no wage (recording how many in a
load log instead of dropping them silently), and refuses a file whose
columns do not match, printing its real header. The map from our column
names to the published headers (`JOB_BANK_COLUMNS`) was read from the
November 2026 English file. The published files end in `.csv` but are
tab-separated and UTF-16 encoded; the loader detects both, and turns the
file's `YYYY/MM/DD` dates into ISO dates. Province names (English or
French) become two-letter codes, hours count as weekly only when the posting
says its hours are per week, and the `unique_posting_id` check flags
postings that appear more than once in a file. The test fixtures are invented rows,
one set in the published layout.

`checks.run_checks` builds the `stg_postings` view and runs data tests on it,
in the spirit of dbt tests: no negative wages, the low end of a wage range not
above the high end, a known province or territory code, months written as
YYYY-MM, and at least one vacancy. Each rule returns its failing rows, so the
weekly refresh can stop before bad data reaches the dashboard.

`statcan.load_table` reads any Statistics Canada full-table CSV: the
dimension columns are found between `DGUID` and `UOM`, values are scaled by
`SCALAR_FACTOR` into plain units, and suppressed (`x`) or unavailable (`..`)
cells are counted and skipped rather than loaded as zero.
`statcan.vacancies_wide` puts the vacancy count and the average offered hourly
wage of each month, region and occupation group side by side, using the series
ID each value keeps, ready to compare with the Job Bank postings.
`statcan.postings_vs_vacancies` does that comparison: Job Bank vacancies next to
the survey's estimate for each quarter, province and occupation group, and how many
Job Bank lists for every 100 the survey counts.
`forecast.next_quarter` forecasts the next quarter's Job Bank vacancies for each
province and group: the same quarter last year with the recent year-over-year change
when a year of history exists, otherwise the latest quarter. Each row names its rule,
and `forecast.backtest` gives the rule's mean absolute percentage error on the past.

`marts.build_marts` builds the analysis tables on the staging view. The first,
`mart_postings_by_category`, has postings, vacancies and the median offered
hourly wage (low end of the range) by month, province and NOC broad
category, counting a posting listed twice in a file once. `mart_top_titles`
ranks the ten most posted job titles in each of those groups, comparing
titles in lower case. `mart_category_change` compares each group's postings
with the calendar month before; if that month was not loaded, the change is
left empty rather than measured across the gap.

## Run it

```bash
pip install -e .
jobmarket load job_bank_2026_11.csv --month 2026-11 --db jobmarket.duckdb
jobmarket vacancies 14100356.csv --table 14100356 --db jobmarket.duckdb
jobmarket forecast --db jobmarket.duckdb
jobmarket dashboard --db jobmarket.duckdb --out site   # site/index.html
```

The command loads the month into the DuckDB file, rebuilds the marts and prints
each quality check. Loading a month that is already there replaces it, so a
corrected file can be loaded again; `--strict` exits with status 1 when a check
fails, for a scheduled job. `jobmarket vacancies` loads a Job Vacancy and Wage Survey
table from Statistics Canada (replacing an earlier load of the same table) and
prints the postings against the survey's vacancies. `jobmarket dashboard` writes one
self-contained HTML page of the latest month (no scripts or remote assets), ready for
GitHub Pages. The monthly files come from the Job Bank open data
page and are not kept in this repository.

## License

MIT. The data belongs to its publishers and is used under the Open
Government Licence - Canada.
