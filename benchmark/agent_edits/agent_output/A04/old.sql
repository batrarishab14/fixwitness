select s.region, s.amt from sales s join (select region, max(amt) as m from sales group by region) x on x.region = s.region and x.m = s.amt
