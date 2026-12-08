with starter as (
    select
        source_relation,
        cast(period_first_day as date) as period_first_day,
        cast(date_trunc('year', period_first_day) as date) as date_year,
        sum(case when account_class = 'Revenue' then period_net_change else 0 end)
            - sum(case when account_class = 'Expense' then period_net_change else 0 end) as period_net_change,
        sum(case when account_class = 'Revenue' then period_net_converted_change else 0 end)
            - sum(case when account_class = 'Expense' then period_net_converted_change else 0 end) as period_net_converted_change
    from gl_balances
    group by source_relation, period_first_day
),
running as (
    select
        *,
        sum(coalesce(period_net_change, 0)) over (
            partition by source_relation
            order by period_first_day
            rows unbounded preceding
        ) as period_ending_balance
    from starter
),
final as (
    select
        source_relation,
        period_first_day,
        date_year,
        period_net_change,
        coalesce(lag(period_ending_balance) over (
            partition by source_relation order by period_first_day
        ), 0) as period_beginning_balance,
        period_ending_balance
    from running
)
select * from final
order by source_relation, period_first_day
