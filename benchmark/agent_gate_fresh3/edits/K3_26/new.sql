select rep_id, sum(qty) * 1.0 / count(qty) as avg_qty from sales group by rep_id
