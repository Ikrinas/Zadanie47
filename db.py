import hashlib
import hmac
import psycopg
from types import SimpleNamespace

SORT_MAP = {
    0: "m.name ASC, m.id ASC",
    1: "current_price ASC, m.name ASC, m.id ASC",
    2: "current_price DESC, m.name ASC, m.id ASC"
}
def get_connection(host, port, dbname, user, password):
    return psycopg.connect(
        host=host,
        port=port,
        dbname=dbname,
        user=user,
        password=password,
        autocommit=True,
        connect_timeout=5
    )
def get_categories(conn):
    with conn.cursor() as cur:
        cur.execute("""
        select id, name from categories order by id;""")
        return cur.fetchall()


def get_catalog(conn, search="", category_id=None, sort_mode=0):

    pattern = f"%{search.strip()}%"
    order_by = SORT_MAP.get(sort_mode, SORT_MAP[0])

    query = f"""
        SELECT m.id, m.name, c.name, m.price,
               COALESCE(SUM(s.quantity), 0),

               CASE
                   WHEN NOT EXISTS (
                       SELECT 1
                       FROM order_items i
                       JOIN orders o ON i.order_id = o.id
                       JOIN stock st ON i.stock_id = st.id
                       WHERE st.model_id = m.id
                       AND o.order_date >= date_trunc('month', CURRENT_DATE) - interval '1 month'
                       AND o.order_date < date_trunc('month', CURRENT_DATE)
                   )
                   THEN ROUND(m.price * 0.75, 2)
                   ELSE m.price
               END AS current_price

        FROM models m
        LEFT JOIN categories c ON m.category_id = c.id
        LEFT JOIN stock s ON m.id = s.model_id

        WHERE (m.name ILIKE %s OR m.description ILIKE %s)
        AND (%s::integer IS NULL OR m.category_id = %s)

        GROUP BY m.id, m.name, c.name, m.price
        ORDER BY {order_by}
    """

    with conn.cursor() as cur:
        cur.execute(
            query,
            (pattern, pattern, category_id, category_id)
        )
        return cur.fetchall()

def get_model(conn, model_id):
    with conn.cursor() as cur:
        cur.execute("""
            SELECT m.id, m.name, m.description, m.price,

                   CASE
                       WHEN NOT EXISTS (
                           SELECT 1
                           FROM order_items i
                           JOIN orders o ON i.order_id = o.id
                           JOIN stock st ON i.stock_id = st.id
                           WHERE st.model_id = m.id
                           AND o.order_date >= date_trunc('month', CURRENT_DATE) - interval '1 month'
                           AND o.order_date < date_trunc('month', CURRENT_DATE)
                       )
                       THEN ROUND(m.price * 0.75, 2)
                       ELSE m.price
                   END AS current_price

            FROM models m
            WHERE m.id = %s
        """, (model_id,))

        return cur.fetchone()

def get_sizes(conn, model_id):
    with conn.cursor() as cur:
        cur.execute("""
                    select distinct size 
                    from stock
                    where model_id = %s
                    and quantity > 0
                    order by size
                        """, (model_id,))
        return cur.fetchall()

def get_users(conn):
    with conn.cursor() as cur:
        cur.execute("""
        select login from users order by id """)
        return cur.fetchall()

def get_user(conn, login, password):
    if not password:
        return None
    with conn.cursor() as cur:
        cur.execute("""
        select u.id, u.full_name, r.name, u.password_hash
        from users u
        join roles r on u.role_id = r.id
        where u.login = %s
        """, (login,))
        row = cur.fetchone()
    if not row:
        return None
    salt, expected = row[3].split(":")
    actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600000)
    return row[:3] if hmac.compare_digest(actual.hex(), expected) else None

def get_orders(conn):
    with conn.cursor() as cur:
        cur.execute("""
            SELECT o.id, u.full_name, o.order_date,
                   COALESCE(SUM(i.quantity * i.unit_price), 0)
            FROM orders o
            JOIN users u ON o.user_id = u.id
            LEFT JOIN order_items i ON o.id = i.order_id
            GROUP BY o.id, u.full_name, o.order_date
            ORDER BY o.id
        """)
        return cur.fetchall()


def get_clients(conn):
    with conn.cursor() as cur:
        cur.execute("""
            SELECT u.id, u.full_name
            FROM users u
            JOIN roles r ON u.role_id = r.id
            WHERE r.name = 'Клиент'
            ORDER BY u.full_name
        """)
        return cur.fetchall()

def create_order(conn, user_id):
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO orders (user_id, order_date)
            VALUES (%s, CURRENT_DATE)
            RETURNING id
        """, (user_id,))

        order_id = cur.fetchone()[0]

    return order_id

def update_order_date(conn, order_id, new_date):
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE orders
            SET order_date = %s
            WHERE id = %s
        """, (new_date, order_id))

        changed = cur.rowcount

    return changed

def get_order_items(conn, order_id):
    with conn.cursor() as cur:
        cur.execute("""
            SELECT i.id, m.name, s.size,
                   i.quantity, i.unit_price
            FROM order_items i
            JOIN stock s ON i.stock_id = s.id
            JOIN models m ON s.model_id = m.id
            WHERE i.order_id = %s
            ORDER BY i.id
        """, (order_id,))

        return cur.fetchall()


def stock_quantity(cur, stock_id):
    cur.execute('SELECT quantity FROM stock WHERE id=%s FOR UPDATE', (stock_id,))
    row = cur.fetchone()
    if row is None:
        raise ValueError('Складская запись не найдена')
    return row[0]

def reconcile_stock(cur, stock_id, before, delta):
    after = stock_quantity(cur, stock_id)
    if after == before:
        cur.execute('UPDATE stock SET quantity=quantity+%s WHERE id=%s', (delta, stock_id))
    elif after != before + delta:
        raise ValueError('Неожиданное изменение остатка. Операция отменена.')
    if stock_quantity(cur, stock_id) != before + delta:
        raise ValueError('Некорректный остаток. Операция отменена.')

def get_stock(conn, model_id):
    with conn.cursor() as cur:
        cur.execute('SELECT id,size,quantity FROM stock WHERE model_id=%s AND quantity>0 ORDER BY size,id', (model_id,))
        return cur.fetchall()


def buy_model(conn, user_id, stock_id, quantity):
    with conn.cursor() as cur:
        cur.execute("""
            SELECT model_id, size
            FROM stock
            WHERE id = %s
        """, (stock_id,))

        row = cur.fetchone()

    if row is None:
        raise ValueError("Складская позиция не найдена")

    model_id, size = row

    model = get_model(conn, model_id)

    if model is None:
        raise ValueError("Модель не найдена")

    model_id, name, description, price, current_price = model

    line = SimpleNamespace(
        stock_id=stock_id,
        model=name,
        size=size,
        price=current_price,
        quantity=quantity
    )

    return checkout_order(conn, user_id, [line])


def check_order_debited(cur, order_id):
    cur.execute("""
        SELECT stock_debited
        FROM orders
        WHERE id = %s
        FOR UPDATE
    """, (order_id,))

    row = cur.fetchone()

    if row is None:
        raise ValueError("Заказ не найден")

    if not row[0]:
        raise ValueError(
            "Нельзя удалить исторический заказ "
            "без списания товара"
        )


def delete_item(conn, item_id, order_id):
    with conn.transaction(), conn.cursor() as cur:

        check_order_debited(cur, order_id)

        cur.execute("""
            SELECT COUNT(*)
            FROM order_items
            WHERE order_id = %s
        """, (order_id,))

        if cur.fetchone()[0] <= 1:
            raise ValueError(
                "Это последняя позиция заказа. "
                "Удалите заказ целиком."
            )

        cur.execute("""
            SELECT stock_id
            FROM order_items
            WHERE id = %s AND order_id = %s
            FOR UPDATE
        """, (item_id, order_id))

        row = cur.fetchone()

        if row is None:
            raise ValueError("Позиция не найдена")

        before = stock_quantity(cur, row[0])

        cur.execute("""
            DELETE FROM order_items
            WHERE id = %s AND order_id = %s
            RETURNING stock_id, quantity
        """, (item_id, order_id))

        row = cur.fetchone()

        if row is None:
            raise ValueError("Позиция уже удалена")

        stock_id, quantity = row

        reconcile_stock(cur, stock_id, before, quantity)

def delete_order(conn, order_id, actor_id):
    with conn.transaction(), conn.cursor() as cur:

        check_order_debited(cur, order_id)

        # Заказ уже заблокирован до конца транзакции.
        cur.execute("""
            SELECT 1 FROM orders o
            JOIN users u ON u.id = %s
            JOIN roles r ON r.id = u.role_id
            WHERE o.id = %s AND (
                r.name = 'Администратор' OR
                (r.name = 'Менеджер' AND o.created_by = u.id)
            )
        """, (actor_id, order_id))
        if not cur.fetchone():
            raise ValueError("Нет прав на удаление этого заказа")

        cur.execute("""
            SELECT stock_id, SUM(quantity)
            FROM order_items
            WHERE order_id = %s
            GROUP BY stock_id
            ORDER BY stock_id
        """, (order_id,))

        rows = cur.fetchall()

        before = {
            sid: stock_quantity(cur, sid)
            for sid, qty in rows
        }

        cur.execute("""
            DELETE FROM order_items
            WHERE order_id = %s
        """, (order_id,))

        for sid, qty in rows:
            reconcile_stock(
                cur, sid, before[sid], qty
            )

        cur.execute("""
            DELETE FROM orders
            WHERE id = %s
        """, (order_id,))


def count_order_items(conn, order_id):
    with conn.cursor() as cur:
        cur.execute('SELECT COUNT(*) FROM order_items WHERE order_id=%s', (order_id,))
        return cur.fetchone()[0]

def get_available_stock(conn, model_id):
    with conn.cursor() as cur:
        cur.execute("""
        select id, size, quantity from stock WHERE model_id=%s AND quantity>0 ORDER BY size,id
        """, (model_id,))
        return cur.fetchall()

def get_stock_quantity(conn, stock_id):
    with conn.cursor() as cur:
        cur.execute("""
            SELECT quantity
            FROM stock
            WHERE id = %s
        """, (stock_id,))

        row = cur.fetchone()

        if row is None:
            raise ValueError("Складская позиция не найдена")

        return row[0]

def checkout_order(conn, user_id, lines, created_by=None):
    if not lines:
        raise ValueError("Черновик пуст")

    for line in lines:
        if type(line.quantity) is not int or line.quantity <= 0:
            raise ValueError("Некорректное количество товара")

    with conn.transaction(), conn.cursor() as cur:

        cur.execute("""
            INSERT INTO orders (
                user_id,
                order_date,
                stock_debited, created_by
            )
            VALUES (%s, CURRENT_DATE, TRUE, %s)
            RETURNING id
        """, (user_id, created_by or user_id))

        order_id = cur.fetchone()[0]

        for line in lines:

            cur.execute("""
                UPDATE stock
                SET quantity = quantity - %s
                WHERE id = %s AND quantity >= %s
                RETURNING id
            """, (
                line.quantity,
                line.stock_id,
                line.quantity
            ))

            if cur.fetchone() is None:
                raise ValueError(
                    f"Недостаточно товара: {line.model}, "
                    f"размер {line.size}"
                )

            cur.execute("""
                INSERT INTO order_items
                    (order_id, stock_id, quantity, unit_price)
                VALUES (%s, %s, %s, %s)
            """, (
                order_id,
                line.stock_id,
                line.quantity,
                line.price
            ))

    return order_id