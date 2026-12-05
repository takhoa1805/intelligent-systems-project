-- Calendar dimension covering the first purchase up to today.
with bounds as (
    select min(purchased_at)::date as first_day,
           greatest(max(purchased_at)::date, current_date) as last_day
    from {{ ref('stg_orders') }}
)
select
    to_char(d, 'YYYYMMDD')::int          as date_key,
    d::date                              as full_date,
    extract(year from d)::int            as year,
    extract(quarter from d)::int         as quarter,
    extract(month from d)::int           as month,
    to_char(d, 'Mon')                    as month_name,
    extract(day from d)::int             as day_of_month,
    extract(isodow from d)::int          as day_of_week,
    extract(isodow from d) in (6, 7)     as is_weekend
from bounds, generate_series(first_day, last_day, interval '1 day') as d
