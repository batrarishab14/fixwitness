select a.id from a where not exists (select 1 from b where b.k = a.k)
