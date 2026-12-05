-- Admin reporting: sales per product (current product attributes), including unsold products.
with sales as (
    select product_id,
           count(distinct order_id) as orders,
           sum(quantity)            as units,
           sum(line_revenue)        as revenue,
           min(purchased_at)        as first_purchased_at,
           max(purchased_at)        as last_purchased_at
    from {{ ref('fact_order_line') }}
    where is_sales and product_id is not null
    group by product_id
)
select
    p.product_id,
    p.product_name,
    c.category_name,
    p.is_active,
    p.data_source,
    coalesce(s.orders, 0)   as orders,
    coalesce(s.units, 0)    as units,
    coalesce(s.revenue, 0)  as revenue,
    s.first_purchased_at,
    s.last_purchased_at
from {{ ref('dim_product') }} p
join {{ ref('dim_category') }} c on c.category_sk = p.category_sk
left join sales s on s.product_id = p.product_id
where p.is_current
