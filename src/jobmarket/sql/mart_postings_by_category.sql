-- Postings, vacancies and the median offered hourly wage (low end of the range)
-- by month, province and NOC broad category. A posting listed more than once in a
-- file (same posting_id) is counted once.
create or replace table mart_postings_by_category as
with deduped as (
    select *
    from stg_postings
    qualify posting_id is null
        or row_number() over (partition by month, posting_id order by posted_date) = 1
)
select
    month,
    province,
    broad_category,
    count(*) as postings,
    sum(vacancies) as vacancies,
    round(median(hourly_low), 2) as median_hourly_low,
    count(hourly_low) as postings_with_wage
from deduped
where broad_category is not null
group by month, province, broad_category
order by month, province, broad_category;
