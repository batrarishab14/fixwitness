select a.activity_date as day, count(distinct a.user_id) as active,
 count(distinct b.user_id) as retained_d7
from activity a left join activity b on b.user_id = a.user_id and b.activity_date = a.activity_date + 7
group by a.activity_date
