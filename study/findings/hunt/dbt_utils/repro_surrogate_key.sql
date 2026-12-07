-- two different inputs, same key (both concatenate to 'a---b')
select
  {{ dbt_utils.generate_surrogate_key(["'a-'", "'-b'"]) }} as k1,
  {{ dbt_utils.generate_surrogate_key(["'a'",  "'--b'"]) }} as k2
-- k1 = k2 = 78846460b65a12f8693a492a567c562e
