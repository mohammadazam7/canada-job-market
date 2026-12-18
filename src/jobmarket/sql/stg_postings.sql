-- One clean row per posting, ready for the marts. Province codes are upper-case
-- and trimmed; the wage range is kept as loaded so checks can see bad values.
create or replace view stg_postings as
select
    month,
    trim(job_title) as job_title,
    noc_code,
    broad_category,
    teer,
    trim(city) as city,
    upper(trim(province)) as province,
    hourly_low,
    hourly_high,
    annual_low,
    annual_high,
    coalesce(vacancies, 1) as vacancies,
    posted_date,
    posting_id
from postings;
