SELECT o.order_id, o.user_id, o.amount_cents
FROM old_order o
JOIN old_user u ON u.user_id = o.user_id
WHERE u.is_del = 0
