-- 横長（1日1行・年限ごとの列）を、縦長（1日×1年限で1行）に直す。
-- 年限が増えても列を書き足さずに済み、集計やグラフで扱いやすいため。
with source as (
    select * from {{ source('mof', 'jgb_yields') }}
),

unpivoted as (
    unpivot source
    on columns(* exclude (date))
    into name tenor_col value yield_pct
)

select
    cast(date as date)                                  as base_date,
    cast(replace(tenor_col, 'y', '') as integer)        as tenor_years,
    cast(yield_pct as double)                           as yield_pct
from unpivoted
-- 値のない年限（昔の10年超など）は行を作らない。unpivot は null を落とすが、念のため明示する
where yield_pct is not null
