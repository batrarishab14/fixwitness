select rep_id, min(qty) from sales group by rep_id having min(qty) > 5
