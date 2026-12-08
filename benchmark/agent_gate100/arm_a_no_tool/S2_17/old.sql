with windowed as (
  select customer_id, lower_bound, upper_bound,
    lead(lower_bound) over (partition by customer_id order by lower_bound, upper_bound) as next_lower_bound,
    row_number() over (partition by customer_id order by lower_bound desc, upper_bound desc) = 1 as is_last_record
  from r
),
calc as (
  select *,
    coalesce(lower_bound <= upper_bound, false) as lower_bound_lte_upper_bound,
    coalesce(upper_bound <= next_lower_bound, is_last_record, false) as upper_bound_lte_next_lower_bound
  from windowed
)
select * from calc
where not (lower_bound_lte_upper_bound and upper_bound_lte_next_lower_bound)
