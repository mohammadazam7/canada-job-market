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
names to the published headers is filled in from the first real file; the
test fixture is synthetic.

## License

MIT. The data belongs to its publishers and is used under the Open
Government Licence - Canada.
