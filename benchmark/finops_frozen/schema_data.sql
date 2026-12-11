CREATE TABLE orders AS SELECT i AS id, i % 100 AS customer_id, ['a','b','c'][i % 3 + 1] AS status, CAST(i % 50 AS DECIMAL(10,2)) AS amount, DATE '2023-01-01' + CAST(i % 1095 AS INTEGER) AS order_date FROM range(3000) t(i);
CREATE TABLE customers AS SELECT i AS id, 'n' || i AS name, 'r' || (i % 5) AS region FROM range(100) t(i);
CREATE TABLE addresses AS SELECT i % 100 AS customer_id, 'city' || i AS city FROM range(300) t(i);
CREATE TABLE order_items AS SELECT i % 3000 AS order_id, i AS item FROM range(9000) t(i);
CREATE TABLE status_map AS SELECT s AS status, 'x' AS kind, s || k AS label FROM (VALUES ('a'),('b'),('c')) a(s), range(3) b(k);
CREATE TABLE calendar_months AS SELECT i AS month FROM range(1,13) t(i);
