-- Singular test: returns rows that FAIL.
-- Ontario has 9 statutory holidays, all on different dates, in every year 2015-2025.
-- A year with a different count means the seed has a missing or extra date.
with per_year as (
    select year(holiday_date) as yr, count(*) as n
    from {{ ref('ontario_holidays') }}
    group by 1
),
years as (
    select unnest(range(2015, 2026)) as yr
)
select y.yr, coalesce(p.n, 0) as n
from years y
left join per_year p using (yr)
where coalesce(p.n, 0) != 9
