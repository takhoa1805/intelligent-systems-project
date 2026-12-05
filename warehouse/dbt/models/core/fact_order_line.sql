{{ config(materialized='incremental', unique_key='order_item_id', on_schema_change='fail') }}
-- Grain: one purchased order line. Each line points to the product version that was
-- valid at purchase time. Incremental: only lines whose order or item was (re)loaded
-- after the last build are processed.
with lines as (
    select
        i.*,
        o.order_status, o.is_completed, o.is_sales, o.purchased_at, o.currency, o.data_source,
        greatest(i._loaded_at, o._loaded_at) as loaded_at
    from {{ ref('stg_order_items') }} i
    join {{ ref('stg_orders') }} o on o.order_id = i.order_id
)
select
    l.order_item_id,
    l.order_id,
    to_char(l.purchased_at, 'YYYYMMDD')::int as date_key,
    p.product_sk,
    l.product_id,
    p.category_sk,
    l.order_status,
    l.is_completed,
    l.is_sales,
    l.data_source,
    l.currency,
    l.quantity,
    l.unit_price,
    l.freight_value,
    l.line_revenue,
    l.purchased_at,
    l.loaded_at
from lines l
left join {{ ref('dim_product') }} p
       on p.product_id = l.product_id
      and l.purchased_at >= p.valid_from
      and l.purchased_at <  p.valid_to
{% if is_incremental() %}
where l.loaded_at > (select coalesce(max(loaded_at), '-infinity'::timestamptz) from {{ this }})
{% endif %}
