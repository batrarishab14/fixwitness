select id, case when den = 0 then null else num / den end as ratio from t
