select x, y from a where not exists (select 1 from b where b.x = a.x and b.y = a.y)
