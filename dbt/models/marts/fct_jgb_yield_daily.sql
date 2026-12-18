-- 日次の利回り。分析の起点になる表
select
    base_date,
    tenor_years,
    yield_pct
from {{ ref('stg_jgb_yields') }}
