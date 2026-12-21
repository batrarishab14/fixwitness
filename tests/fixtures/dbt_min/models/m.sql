-- Written by Gemini
select a from {{ ref('x') }} where q >= {{ var('min_qty') }}
