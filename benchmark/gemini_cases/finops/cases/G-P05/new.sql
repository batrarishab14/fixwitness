SELECT o.id, o.status FROM orders o JOIN status_map m ON m.status = o.status
