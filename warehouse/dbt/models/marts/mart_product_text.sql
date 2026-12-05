-- ML input: one text document per current product for word embeddings.
-- category_document uses only authentic source text (the translated category name);
-- full_document adds the generated catalogue copy, flagged by is_synthetic.
select
    p.product_id,
    p.product_name,
    c.category_name,
    c.source_category_name,
    s.description,
    s.tags,
    p.is_active,
    p.is_synthetic,
    p.data_source,
    lower(c.category_name) as category_document,
    lower(concat_ws(' ', c.category_name, p.product_name, s.description,
                    array_to_string(s.tags, ' '))) as full_document
from {{ ref('dim_product') }} p
join {{ ref('dim_category') }} c on c.category_sk = p.category_sk
join {{ ref('stg_products') }} s on s.product_id = p.product_id
where p.is_current
