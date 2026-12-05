select
    id                          as order_item_id,
    order_id,
    product_id,
    product_name,
    quantity,
    unit_price,
    coalesce(freight_value, 0)  as freight_value,
    quantity * unit_price       as line_revenue,
    seller_id,
    _loaded_at
from {{ source('raw', 'order_items') }}
