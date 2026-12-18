-- 各月の最終営業日の値。50年分を毎日描くと点が多すぎるので、長い推移のグラフはこれを使う
with spread as (
    select * from {{ ref('mart_spread_daily') }}
),

ranked as (
    select
        *,
        row_number() over (partition by date_trunc('month', base_date) order by base_date desc) as rn
    from spread
)

select
    cast(date_trunc('month', base_date) as date) as month,
    base_date,
    y2,
    y10,
    y30,
    spread_10y_2y_bp
from ranked
where rn = 1
order by month
