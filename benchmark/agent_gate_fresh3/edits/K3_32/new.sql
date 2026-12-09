select region, sum(case when qty > 0 then qty end) from sales group by region
