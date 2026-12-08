select id, dept, salary
from (
  select id, dept, salary,
         rank() over (partition by dept order by salary desc nulls last) as rk
  from emp
) ranked
-- rank() = 1 + number of strictly higher salaries in the same dept, so rk <= 3
-- is the same as "fewer than 3 higher salaries". NULL dept / NULL salary rows
-- never had a higher salary counted against them, so they are always kept.
where rk <= 3
   or dept is null
   or salary is null
