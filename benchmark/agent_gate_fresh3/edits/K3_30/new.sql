select s.rep_id, max(s.qty) from sales s group by s.rep_id having max(s.qty) > 5
