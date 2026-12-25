SELECT o.id, o.order_date, o.user_id, o.created_by, i.stock_id,
       i.quantity AS pairs, i.unit_price, s.quantity AS stock
FROM orders o JOIN order_items i ON o.id = i.order_id
JOIN stock s ON i.stock_id = s.id
ORDER BY o.id, i.id;

SELECT s.id, m.name, s.size, s.quantity
FROM stock s JOIN models m ON m.id = s.model_id ORDER BY s.id;
