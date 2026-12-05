{# Deterministic surrogate key: md5 hash of an entity prefix and its natural key.
   Stable across rebuilds, so facts and dimensions always join consistently. #}
{% macro surrogate_key(prefix, column) -%}
  md5('{{ prefix }}|' || cast({{ column }} as text))
{%- endmacro %}
