-- Admin reporting: monthly sales per category.
select
    date_trunc('month', f.purchased_at)::date as month,
    c.category_name,
    f.currency,
    count(distinct f.order_id)  as orders,
    sum(f.quantity)             as units,
    sum(f.line_revenue)         as revenue
from {{ ref('fact_order_line') }} f
join {{ ref('dim_category') }} c on c.category_sk = f.category_sk
where f.is_sales
group by 1, 2, 3
