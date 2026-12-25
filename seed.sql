BEGIN;
INSERT INTO categories (id, name) VALUES (1, 'Кеды');
INSERT INTO categories (id, name) VALUES (2, 'Ботинки');
SELECT setval(pg_get_serial_sequence('categories', 'id'), max(id)) FROM categories;
INSERT INTO roles (id, name) VALUES (1, 'Клиент');
INSERT INTO roles (id, name) VALUES (3, 'Менеджер');
INSERT INTO roles (id, name) VALUES (4, 'Администратор');
SELECT setval(pg_get_serial_sequence('roles', 'id'), max(id)) FROM roles;
INSERT INTO models (id, category_id, name, description, price) VALUES (1, 1, 'Город', 'Кеды для прогулок', 3000.00);
INSERT INTO models (id, category_id, name, description, price) VALUES (2, 1, 'Старт', 'Кеды для активного отдыха', 3500.00);
INSERT INTO models (id, category_id, name, description, price) VALUES (3, 2, 'Север', NULL, 4500.00);
SELECT setval(pg_get_serial_sequence('models', 'id'), max(id)) FROM models;
INSERT INTO stock (id, model_id, size, quantity) VALUES (1, 1, 40, 3);
INSERT INTO stock (id, model_id, size, quantity) VALUES (2, 1, 41, 3);
INSERT INTO stock (id, model_id, size, quantity) VALUES (3, 3, 40, 2);
SELECT setval(pg_get_serial_sequence('stock', 'id'), max(id)) FROM stock;
INSERT INTO users (id, full_name, login, role_id, password_hash) VALUES (1, 'Анна Смирнова', 'anna', 1, '0f55298a26bf8371fbd23f1599eaa96a:21f95ec541de1f9a5ba4ad210d8e4f9d8f737a49dd47fe95d53e9b7caed2d79f');
INSERT INTO users (id, full_name, login, role_id, password_hash) VALUES (2, 'Ольга Соколова', 'client', 1, 'dce62bcaa25551a8c765fe024c19434a:827f385093cb49ac6a89deeb3d25125acdcc31b758b1cbdbdd7968888104301e');
INSERT INTO users (id, full_name, login, role_id, password_hash) VALUES (3, 'Иван Петров', 'manager', 3, 'f1a31e90c93e447bed3ee5399768a6ec:45ad080fe480d4d731a11640420cb119198a072866f958f152b4a59c90045a83');
INSERT INTO users (id, full_name, login, role_id, password_hash) VALUES (4, 'Мария Иванова', 'admin', 4, '888c26b349baf7456db32aa3508faa15:4a18331a6b111856d7db69182a49bda33b48230805b88a7a35aef8534065a7b8');
SELECT setval(pg_get_serial_sequence('users', 'id'), max(id)) FROM users;
INSERT INTO orders (id, user_id, order_date, stock_debited) VALUES (1, 1, (date_trunc('month', CURRENT_DATE) - interval '1 day')::date, false);
SELECT setval(pg_get_serial_sequence('orders', 'id'), max(id)) FROM orders;
INSERT INTO order_items (id, order_id, stock_id, quantity, unit_price) VALUES (1, 1, 1, 2, 3000.00);
INSERT INTO order_items (id, order_id, stock_id, quantity, unit_price) VALUES (2, 1, 3, 1, 4500.00);
SELECT setval(pg_get_serial_sequence('order_items', 'id'), max(id)) FROM order_items;
-- Контрольная покупка одной пары размера 41. Исторический заказ оставлен без списания.
INSERT INTO orders (user_id, order_date, stock_debited, created_by)
VALUES (2, CURRENT_DATE, TRUE, 2);
UPDATE stock SET quantity = quantity - 1 WHERE id = 2;
INSERT INTO order_items (order_id, stock_id, quantity, unit_price)
VALUES (2, 2, 1, 3000.00);
COMMIT;
