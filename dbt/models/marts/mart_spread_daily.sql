-- 長短の金利差（10年 − 2年）を日ごとに出す。単位は bp（0.01%）。
-- 差が小さい・マイナスだと「長期より短期の金利が高い」状態で、景気の見方の材料によく使われる
with daily as (
    select * from {{ ref('fct_jgb_yield_daily') }}
),

wide as (
    select
        base_date,
        max(case when tenor_years = 2 then yield_pct end)  as y2,
        max(case when tenor_years = 10 then yield_pct end) as y10,
        max(case when tenor_years = 30 then yield_pct end) as y30
    from daily
    group by base_date
)

select
    base_date,
    y2,
    y10,
    y30,
    round((y10 - y2) * 100, 1) as spread_10y_2y_bp
from wide
-- 10年の値がそろう 1986年7月以降だけを残す
where y2 is not null and y10 is not null
order by base_date
