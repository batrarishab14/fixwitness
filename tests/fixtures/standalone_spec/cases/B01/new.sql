SELECT id, amount FROM orders WHERE COALESCE(status, '') <> 'cancelled'
