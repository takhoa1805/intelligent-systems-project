-- ML input: one market basket per completed order, as the sorted set of distinct
-- product ids (repeated units of a product count once). purchased_at supports the
-- chronological train / hold-out split.
select
    order_id,
    min(purchased_at)                                   as purchased_at,
    min(data_source)                                    as data_source,
    array_agg(distinct product_id order by product_id)  as product_ids,
    array_agg(distinct category_sk order by category_sk) as category_sks,
    count(distinct product_id)                          as n_products,
    count(distinct category_sk)                         as n_categories,
    sum(quantity)                                       as n_units
from {{ ref('fact_order_line') }}
where is_completed and product_id is not null
group by order_id
