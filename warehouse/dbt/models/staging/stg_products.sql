select
    id                         as product_id,
    category_id,
    trim(name)                 as product_name,
    coalesce(description, '')  as description,
    coalesce(tags, '{}')       as tags,
    price                      as list_price,
    stock,
    active                     as is_active,
    rating,
    currency,
    data_source,
    source_id,
    synthetic_catalog          as is_synthetic,
    created_at,
    updated_at,
    _loaded_at
from {{ source('raw', 'products') }}
