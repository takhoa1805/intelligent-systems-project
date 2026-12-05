-- Admin reporting: daily sales indicators (excludes canceled and unavailable orders).
select
    f.date_key,
    d.full_date,
    f.currency,
    count(distinct f.order_id)                                  as orders,
    sum(f.quantity)                                             as units,
    sum(f.line_revenue)                                         as revenue,
    sum(f.freight_value)                                        as freight,
    round(sum(f.line_revenue) / count(distinct f.order_id), 2)  as average_order_value
from {{ ref('fact_order_line') }} f
join {{ ref('dim_date') }} d on d.date_key = f.date_key
where f.is_sales
group by f.date_key, d.full_date, f.currency
