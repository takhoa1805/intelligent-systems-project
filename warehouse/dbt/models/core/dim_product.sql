-- Slowly changing (type 2) product dimension built from the snapshot.
-- * A version is created only when a tracked attribute changes (see snap_products).
-- * A new version becomes valid from the product's updated_at observed at that refresh,
--   i.e. the time of the edit, not the time the refresh ran. (If the same product was
--   touched again before the refresh, e.g. by a checkout, the later touch time is used.)
-- * The first version of each product is valid from 1900-01-01 so that historical
--   orders placed before the warehouse existed still join to it.
with versions as (
    select
        *,
        row_number() over (partition by product_id order by dbt_valid_from) as version_no
    from {{ ref('snap_products') }}
),
bounded as (
    select
        *,
        case when version_no = 1 then timestamp '1900-01-01'
             else updated_at at time zone 'UTC' end as valid_from
    from versions
)
select
    dbt_scd_id                                          as product_sk,
    product_id,
    {{ surrogate_key('category', 'category_id') }}      as category_sk,
    category_id,
    product_name,
    list_price,
    is_active,
    is_synthetic,
    data_source,
    version_no,
    valid_from,
    coalesce(lead(valid_from) over (partition by product_id order by version_no),
             timestamp '9999-12-31')                    as valid_to,
    dbt_valid_to is null                                as is_current
from bounded
