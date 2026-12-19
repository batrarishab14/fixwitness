"""Source table DDL per case (written by us from the columns each case's SQL reads)."""
S = {
"AQ-01": "create table orders(order_id int, customer_id int, order_date date, status varchar, amount_cents int, deleted_at timestamp);",
"AQ-02": "create table subscriptions(subscription_id int, account_id int, plan_tier varchar, monthly_fee_usd double, is_active boolean, is_test_account boolean);"
         "create table verified_accounts(account_id int, segment varchar);",
"AQ-03": "create table order_lines(order_id int, line_item_id int, store_id int, order_date date, net_price double, line_status varchar);",
"AQ-04": "create table invoices(invoice_id int, account_id int, invoice_month date, gross_amount double, discount_amount double, status varchar);",
"AQ-05": "create table tickets(ticket_id int, customer_tier varchar, created_date date, resolved_date date, channel varchar);"
         "create table escalations(escalation_id int, ticket_id int, severity varchar);",
"AQ-06": "create table shipments(shipment_id int, warehouse_id int, order_id int, shipped_date date, carrier_status varchar);",
"AQ-07": "create table leads(lead_id int, email_domain varchar, channel varchar, created_date date, is_bot boolean);"
         "create table converted_leads(lead_id int);",
"AQ-08": "create table billings(billing_id int, account_id int, billing_month date, base_fee double, credit_amount double, billing_status varchar);",
"AQ-09": "create table sales(sale_id int, region varchar, sale_date date, amount_usd double, is_valid boolean);",
"AQ-10": "create table card_transactions(tx_id int, merchant_id int, tx_date date, status varchar, amount_usd double);",
}
