-- Month over month change in postings by province and NOC broad category. Built on
-- mart_postings_by_category. The previous month is the calendar month before, not
-- the last month that happens to be loaded, so a gap in the files gives no change
-- rather than a change across two months.
create or replace table mart_category_change as
with cur as (
    select month, province, broad_category, postings,
           strftime(strptime(month || '-01', '%Y-%m-%d') - interval 1 month, '%Y-%m')
               as previous_month
    from mart_postings_by_category
)
select
    cur.month,
    cur.province,
    cur.broad_category,
    cur.postings,
    prev.postings as previous_postings,
    cur.postings - prev.postings as change,
    round(100.0 * (cur.postings - prev.postings) / prev.postings, 1) as change_pct
from cur
left join mart_postings_by_category prev
    on prev.month = cur.previous_month
    and prev.province = cur.province
    and prev.broad_category = cur.broad_category
order by cur.month, cur.province, cur.broad_category;
