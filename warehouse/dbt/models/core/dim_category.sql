select
    {{ surrogate_key('category', 'category_id') }} as category_sk,
    category_id,
    category_name,
    category_slug,
    source_category_name,
    data_source
from {{ ref('stg_categories') }}
