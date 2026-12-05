-- Consistency: total revenue in the daily sales mart equals the fact table total.
with fact as (select coalesce(sum(line_revenue), 0) as revenue from {{ ref('fact_order_line') }} where is_sales),
     mart as (select coalesce(sum(revenue), 0) as revenue from {{ ref('mart_sales_daily') }})
select fact.revenue as fact_revenue, mart.revenue as mart_revenue
from fact, mart
where abs(fact.revenue - mart.revenue) > 0.01
