-- イールドカーブは3時点そろっていて、それぞれ10年を含むはず（ページの比較が成り立つ条件）
with per_snapshot as (
    select snapshot, count(*) as tenors, max(case when tenor_years = 10 then 1 else 0 end) as has_10y
    from {{ ref('mart_yield_curve') }}
    group by snapshot
)
select 'snapshot が3つでない' as problem from (select count(*) as n from per_snapshot) where n <> 3
union all
select '10年がない: ' || snapshot from per_snapshot where has_10y = 0
