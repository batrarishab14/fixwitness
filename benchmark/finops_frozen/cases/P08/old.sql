SELECT o.id, m.label FROM orders o JOIN (SELECT status, MIN(label) AS label FROM status_map GROUP BY status) m ON m.status=o.status
