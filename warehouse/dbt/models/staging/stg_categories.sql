select
    id                         as category_id,
    trim(name)                 as category_name,
    slug                       as category_slug,
    source_category_name,
    data_source
from {{ source('raw', 'categories') }}
