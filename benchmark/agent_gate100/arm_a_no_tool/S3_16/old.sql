select e.* from emp e
where (select count(*) from emp e2 where e2.dept = e.dept and e2.salary > e.salary) < 3
