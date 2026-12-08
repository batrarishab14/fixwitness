select id, dept, salary
from (
  select id, dept, salary,
         rank() over (partition by dept order by salary desc) as r
  from emp
) t
where dept is null or salary is null or r <= 3
