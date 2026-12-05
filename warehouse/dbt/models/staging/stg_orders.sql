{% set completed = var('completed_statuses') %}
{% set non_sales = var('non_sales_statuses') %}
select
    id                                                    as order_id,
    order_number,
    lower(trim(status))                                   as order_status,
    lower(trim(status)) in ('{{ completed | join("', '") }}')     as is_completed,
    lower(trim(status)) not in ('{{ non_sales | join("', '") }}') as is_sales,
    -- Olist rows keep their source purchase time; storefront orders use their creation time (UTC).
    coalesce(purchased_at, created_at at time zone 'UTC') as purchased_at,
    currency,
    subtotal,
    shipping_total,
    total,
    customer_id,
    data_source,
    source_id,
    _loaded_at
from {{ source('raw', 'orders') }}
