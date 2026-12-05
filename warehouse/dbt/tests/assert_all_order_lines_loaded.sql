-- Completeness: every staged order line must reach the fact table.
select i.order_item_id
from {{ ref('stg_order_items') }} i
join {{ ref('stg_orders') }} o on o.order_id = i.order_id
left join {{ ref('fact_order_line') }} f on f.order_item_id = i.order_item_id
where f.order_item_id is null
