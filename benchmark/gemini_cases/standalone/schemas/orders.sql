CREATE TABLE orders (id INT, customer_id INT, status VARCHAR, amount DECIMAL(10,2), order_date DATE);
CREATE TABLE customers (id INT, name VARCHAR, region VARCHAR);
CREATE TABLE addresses (customer_id INT, city VARCHAR);
