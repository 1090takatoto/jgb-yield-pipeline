-- 10年金利が1営業日で1%（100bp）以上動いた日を返す。
-- 2000年以降の実データの最大は数十bpなので、これを超えたら桁の読み違いなどを疑う
with s as (
    select
        base_date,
        y10,
        lag(y10) over (order by base_date) as prev_y10
    from {{ ref('mart_spread_daily') }}
    where base_date >= date '2000-01-01'
)
select base_date, prev_y10, y10
from s
where abs(y10 - prev_y10) >= 1.0
