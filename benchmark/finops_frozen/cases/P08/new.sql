SELECT o.id, m.label FROM orders o JOIN status_map m ON m.status=o.status
