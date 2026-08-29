-- Singular business test:
-- Asserts that fct_daily_revenue matches the sum of completed order amounts from stg_orders.
-- Returns failing rows if discrepancies exist (e.g. from unexpected join fan-outs or drops).
with expected as (
    select
        order_date,
        count(*) as expected_completed_rows,
        round(sum(amount_usd), 2) as expected_revenue
    from {{ ref('stg_orders') }}
    where status = 'completed'
    group by 1
),
actual as (
    select
        order_date,
        completed_order_rows as actual_completed_rows,
        round(daily_revenue, 2) as actual_revenue
    from {{ ref('fct_daily_revenue') }}
)
select
    coalesce(e.order_date, a.order_date) as order_date,
    e.expected_revenue,
    a.actual_revenue,
    e.expected_completed_rows,
    a.actual_completed_rows
from expected e
full outer join actual a on e.order_date = a.order_date
where abs(coalesce(e.expected_revenue, 0) - coalesce(a.actual_revenue, 0)) > 0.01
   or coalesce(e.expected_completed_rows, 0) != coalesce(a.actual_completed_rows, 0)
