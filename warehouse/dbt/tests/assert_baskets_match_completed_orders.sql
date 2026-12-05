-- Consistency: one basket per completed order that has at least one product line.
with expected as (
    select count(distinct o.order_id) as n
    from {{ ref('stg_orders') }} o
    join {{ ref('stg_order_items') }} i on i.order_id = o.order_id
    where o.is_completed and i.product_id is not null
)
select expected.n, (select count(*) from {{ ref('mart_baskets') }}) as baskets
from expected
where expected.n <> (select count(*) from {{ ref('mart_baskets') }})
