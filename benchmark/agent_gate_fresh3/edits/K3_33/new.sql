select region, sum(case when qty >= 0 then qty else 0 end) from sales group by region
