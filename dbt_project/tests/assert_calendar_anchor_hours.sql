-- Singular test: returns rows that FAIL.
-- Hand-checked anchor hours for the UTC -> fixed-EST calendar columns (est_dow: Sunday = 0).
-- Anchor 1 crosses a month and a day boundary: 2023-02-01 03:00 UTC is still Tue 2023-01-31 22:00 EST.
-- Anchor 2 is New Year's Day midnight: 2024-01-01 05:00 UTC = Mon 2024-01-01 00:00 EST, a holiday.
-- Anchor 3 is a July afternoon: 2024-07-15 19:00 UTC = Mon 14:00 fixed EST, or 15:00 Toronto local
-- (daylight saving) when var calendar_clock is toronto.
-- Anchor 4 is day 366 of a leap year: 2024-12-31 17:00 UTC = Tue 12:00 EST, week 53 folded into 52.
-- est_week = days 1-7 -> 1, 8-14 -> 2 ... capped at 52 (checked: Jan 31 = day 31 -> 5; Jul 15 2024 = day 197 -> 29).
-- A missing anchor hour also fails, so the test cannot pass by finding nothing.
with anchors as (
    select timestamptz '2023-02-01 03:00:00+00' as t, 22 as h, 2 as dow, 1 as mo, 5 as wk, date '2023-01-31' as d, false as hol
    union all
    select timestamptz '2024-01-01 05:00:00+00', 0, 1, 1, 1, date '2024-01-01', true
    union all
    select timestamptz '2024-07-15 19:00:00+00', {{ 14 if var('calendar_clock') == 'fixed_est' else 15 }}, 1, 7, 29, date '2024-07-15', false
    union all
    select timestamptz '2024-12-31 17:00:00+00', 12, 2, 12, 52, date '2024-12-31', false
)
select a.t, m.est_hour, m.est_dow, m.est_month, m.est_week, m.est_date, m.is_holiday
from anchors a
left join {{ ref('hourly_demand_weather') }} m on m.hour_start_utc = a.t
where m.hour_start_utc is null
   or m.est_hour != a.h or m.est_dow != a.dow or m.est_month != a.mo or m.est_week != a.wk
   or m.est_date != a.d or m.is_holiday != a.hol
