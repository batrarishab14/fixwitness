select rep_id, max(qty) from sales group by rep_id having max(qty) > 5
