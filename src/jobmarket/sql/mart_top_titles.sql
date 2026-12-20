-- The most posted job titles by month, province and NOC broad category, ranked by
-- posting count (ties broken alphabetically). Titles are compared in lower case with
-- spaces trimmed, and a posting listed twice in a file is counted once.
create or replace table mart_top_titles as
with deduped as (
    select *
    from stg_postings
    qualify posting_id is null
        or row_number() over (partition by month, posting_id order by posted_date) = 1
),
titles as (
    select month, province, broad_category, lower(trim(job_title)) as job_title,
           count(*) as postings
    from deduped
    where broad_category is not null and job_title is not null
    group by all
)
select *,
       row_number() over (
           partition by month, province, broad_category
           order by postings desc, job_title
       ) as title_rank
from titles
qualify title_rank <= 10
order by month, province, broad_category, title_rank;
