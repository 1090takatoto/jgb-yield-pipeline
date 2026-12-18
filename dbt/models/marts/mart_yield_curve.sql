-- イールドカーブ（年限ごとの利回り）を3時点で並べる：最新・1か月前・1年前。
-- 「1か月前」は、最新の日の1か月前の日か、それより前で一番近い営業日とする（休日に当たっても欠けないように）
with daily as (
    select * from {{ ref('fct_jgb_yield_daily') }}
),

dates as (
    select distinct base_date from daily
),

latest as (
    select max(base_date) as d from dates
),

snapshots as (
    select 1 as snapshot_order, '最新' as snapshot, (select d from latest) as as_of
    union all
    select 2, '1か月前', (select max(base_date) from dates where base_date <= (select d from latest) - interval 1 month)
    union all
    select 3, '1年前', (select max(base_date) from dates where base_date <= (select d from latest) - interval 1 year)
)

select
    s.snapshot_order,
    s.snapshot,
    s.as_of,
    d.tenor_years,
    d.yield_pct
from snapshots s
join daily d on d.base_date = s.as_of
order by s.snapshot_order, d.tenor_years
