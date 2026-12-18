-- 1基準日×1年限で1行のはず。重複があれば、その組を返す（返った行があれば失敗）
select base_date, tenor_years, count(*) as n
from {{ ref('fct_jgb_yield_daily') }}
group by base_date, tenor_years
having count(*) > 1
