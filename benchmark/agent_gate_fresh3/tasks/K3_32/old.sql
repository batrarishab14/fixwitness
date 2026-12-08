select region, sum(qty) filter (where qty > 0) from sales group by region
