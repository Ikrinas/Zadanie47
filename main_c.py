import sys
from pathlib import Path
from time import perf_counter
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QInputDialog,
    QMessageBox, QLineEdit, QWidget,
    QVBoxLayout, QHBoxLayout, QLabel,
    QFrame, QComboBox, QPushButton,
    QStackedWidget, QTableWidget, QTableWidgetItem, QAbstractItemView,
)
from PyQt6 import uic
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from datetime import date
from order_draft import Order, OrderLine

from db import (
    get_connection, get_catalog, get_categories,
    get_users, get_user, get_model, get_sizes,
    get_stock, get_clients,
    get_orders, get_order_items,
    update_order_date, delete_item, delete_order,
    get_stock_quantity, checkout_order
)

IMAGE_MAP = {1: "city.jpg",3: "sever.jpg"}
ROLE_ACTIONS = {
    "Клиент": "Просмотр каталога, оформление покупки",
    "Менеджер": "Оформление заказов клиентам, просмотр, изменение даты и удаление своих заказов",
    "Администратор": "Просмотр заказов, изменение даты, удаление заказов и позиций"
}

class CatalogWindow(QMainWindow):

    def __init__(self, conn):
        super().__init__()

        self.base_dir = Path(__file__).resolve().parent
        uic.loadUi(self.base_dir / "ui" / "catalog.ui", self)

        self.conn = conn
        self.setWindowTitle(f"Магазин обуви — {conn.info.dbname}")

        self.categoryCombo.clear()
        self.categoryCombo.addItem("Все категории", None)

        categories = get_categories(self.conn)

        for category_id, category_name in categories:
            self.categoryCombo.addItem(category_name, category_id)

        self.sortCombo.clear()

        self.sortCombo.addItems([
            "По названию",
            "Сначала дешёвые (с учётом скидки)",
            "Сначала дорогие (с учётом скидки)"
        ])

        self.scroll_widget = QWidget()
        self.scroll_layout = QVBoxLayout(self.scroll_widget)

        self.scroll_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.scrollArea.setWidgetResizable(True)
        self.scrollArea.setWidget(self.scroll_widget)

        self.searchButton.clicked.connect(self.load_catalog)
        self.DelButton.clicked.connect(self.reset_catalog)
        self.searchEdit.returnPressed.connect(self.load_catalog)

        self.categoryCombo.currentIndexChanged.connect(self.load_catalog)
        self.sortCombo.currentIndexChanged.connect(self.load_catalog)

        self.current_user = None
        self.current_model_id = None

        self.draft = Order()

        self.catalog_page = self.takeCentralWidget()

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self.stack.addWidget(self.catalog_page)

        self.userLabel = QLabel()
        self.actionsLabel = QLabel()

        self.logoutButton = QPushButton("Выйти")
        self.logoutButton.clicked.connect(self.logout)

        self.ordersButton = QPushButton("Заказы")
        self.ordersButton.clicked.connect(self.show_orders)
        self.ordersButton.hide()

        self.draftButton = QPushButton("Черновик (0)")
        self.draftButton.clicked.connect(self.show_draft)
        self.draftButton.hide()

        user_layout = QHBoxLayout()

        user_layout.addWidget(self.userLabel)
        user_layout.addStretch()
        user_layout.addWidget(self.ordersButton)
        user_layout.addWidget(self.draftButton)
        user_layout.addWidget(self.logoutButton)

        self.verticalLayout.insertLayout(0, user_layout)
        self.verticalLayout.insertWidget(1, self.actionsLabel)

        self.create_login_page()
        self.create_model_page()
        self.create_orders_page()
        self.create_draft_page()

        self.stack.setCurrentWidget(self.login_page)

        self.loaded = True

    def create_draft_page(self):
        self.draft_page = QWidget()

        layout = QVBoxLayout(self.draft_page)

        back_button = QPushButton("Назад")
        back_button.clicked.connect(self.back_to_catalog)

        layout.addWidget(back_button)
        layout.addWidget(QLabel("Черновик заказа"))

        self.draft_table = QTableWidget()
        self.draft_table.setColumnCount(5)

        self.draft_table.setHorizontalHeaderLabels(
            ["Модель", "Размер", "Цена", "Количество", "Сумма"]
        )

        self.draft_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        layout.addWidget(self.draft_table)

        self.totalLabel = QLabel("Итого: 0 руб.")
        layout.addWidget(self.totalLabel)

        self.checkoutButton = QPushButton("Оформить заказ")
        self.checkoutButton.clicked.connect(
            self.checkout_draft
        )

        self.cancelButton = QPushButton("Отменить заказ")
        self.cancelButton.clicked.connect(
            self.cancel_draft
        )

        self.draft_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.draft_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.removeButton = QPushButton("Удалить выбранную позицию")
        self.removeButton.clicked.connect(self.remove_draft_line)
        layout.addWidget(self.removeButton)
        layout.addWidget(self.checkoutButton)
        layout.addWidget(self.cancelButton)

        self.stack.addWidget(self.draft_page)

        self.refresh_draft()


    def fill_table(self, table, rows):
        table.blockSignals(True)

        try:
            table.clearContents()
            table.setRowCount(len(rows))

            for row_index, row in enumerate(rows):
                for column_index, value in enumerate(row):
                    table.setItem(
                        row_index,
                        column_index,
                        QTableWidgetItem(str(value))
                    )

            table.horizontalHeader().setSectionResizeMode(
                table.horizontalHeader().ResizeMode.Stretch
            )

        finally:
            table.blockSignals(False)

    def selected_id(self, table):
        rows = table.selectionModel().selectedRows()

        if not rows:
            return None

        row = rows[0].row()

        return int(table.item(row, 0).text())

    def refresh_orders(self, selected=None):
        try:
            rows = get_orders(self.conn)

            self.fill_table(self.orders_table, rows)

            if rows:
                index = next((i for i, row in enumerate(rows) if row[0] == selected), len(rows) - 1)
                self.orders_table.selectRow(index)

            self.load_order_items()

            return True

        except Exception as e:
            QMessageBox.warning(
                self, "Ошибка БД", str(e)
            )
            return False

    def load_order_items(self):
        order_id = self.selected_id(self.orders_table)

        if order_id is None:
            self.fill_table(self.items_table, [])
            return

        try:
            rows = get_order_items(
                self.conn, order_id
            )

            self.fill_table(self.items_table, rows)

        except Exception as e:
            self.fill_table(self.items_table, [])

            QMessageBox.warning(
                self, "Ошибка БД", str(e)
            )

    def refresh_draft(self):
        rows = []

        for line in self.draft.lines:
            rows.append((
                line.model,
                line.size,
                f"{line.price:.2f}",
                line.quantity,
                f"{line.subtotal():.2f}"
            ))

        self.fill_table(self.draft_table, rows)

        self.totalLabel.setText(
            f"Итого: {self.draft.total():.2f} руб."
        )

        count = len(self.draft.lines)

        self.draftButton.setText(
            f"Черновик ({count})"
        )

        self.checkoutButton.setEnabled(count > 0)
        self.cancelButton.setEnabled(count > 0)
        self.removeButton.setEnabled(count > 0)
        if count:
            self.draft_table.selectRow(0)

    def remove_draft_line(self):
        row = self.draft_table.currentRow()
        if 0 <= row < len(self.draft.lines):
            self.draft.remove_line(self.draft.lines[row].stock_id)
            self.refresh_draft()


    def show_draft(self):
        if not self.require_role(["Клиент", "Менеджер"]):
            return

        self.refresh_draft()

        self.stack.setCurrentWidget(self.draft_page)


    def show_orders(self):
        if not self.require_role(
            ["Менеджер", "Администратор"]
        ):
            return

        is_admin = self.get_role() == "Администратор"

        self.newOrderButton.setVisible(not is_admin)
        self.deleteItemButton.setVisible(is_admin)
        self.deleteOrderButton.setVisible(True)
        self.deleteOrderButton.setText("Удалить заказ" if is_admin else "Удалить свой заказ")

        if self.refresh_orders():
            self.stack.setCurrentWidget(self.orders_page)

    def change_selected_date(self):
        if not self.require_role(
            ["Менеджер", "Администратор"]
        ):
            return

        order_id = self.selected_id(self.orders_table)

        if order_id is None:
            QMessageBox.warning(
                self, "Ошибка", "Выберите заказ"
            )
            return

        new_date, ok = QInputDialog.getText(
            self,
            "Изменение даты",
            "Введите дату в формате ГГГГ-ММ-ДД:",
            text=date.today().isoformat()
        )

        if not ok:
            return

        try:
            new_date = date.fromisoformat(new_date.strip())

            changed = update_order_date(
                self.conn, order_id, new_date
            )

            if changed != 1:
                raise ValueError("Заказ не найден")

            self.refresh_orders(order_id)
            self.load_catalog()

            QMessageBox.information(
                self, "Успешно", "Дата изменена"
            )

        except Exception as e:
            QMessageBox.warning(
                self, "Ошибка изменения даты", str(e)
            )

    def delete_selected_item(self):
        if not self.require_role(["Администратор"]):
            return

        order_id = self.selected_id(self.orders_table)
        item_id = self.selected_id(self.items_table)

        if order_id is None or item_id is None:
            QMessageBox.warning(
                self, "Ошибка", "Выберите позицию заказа"
            )
            return

        answer = QMessageBox.question(
            self,
            "Подтверждение",
            "Удалить выбранную позицию?",
            QMessageBox.StandardButton.Yes |
            QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            delete_item(
                self.conn, item_id, order_id
            )

            self.refresh_orders(order_id)
            self.load_catalog()

            QMessageBox.information(
                self, "Успешно", "Позиция удалена"
            )

        except Exception as e:
            QMessageBox.warning(
                self, "Ошибка удаления", str(e)
            )

    def delete_selected_order(self):
        if not self.require_role(["Менеджер", "Администратор"]):
            return

        order_id = self.selected_id(self.orders_table)

        if order_id is None:
            QMessageBox.warning(
                self, "Ошибка", "Выберите заказ"
            )
            return

        answer = QMessageBox.question(
            self,
            "Подтверждение",
            f"Удалить заказ № {order_id}?",
            QMessageBox.StandardButton.Yes |
            QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            delete_order(self.conn, order_id, self.current_user[0])

            self.refresh_orders(order_id)
            self.load_catalog()

            QMessageBox.information(
                self, "Успешно", "Заказ удалён"
            )

        except Exception as e:
            QMessageBox.warning(
                self, "Ошибка удаления", str(e)
            )

    def get_role(self):
        if self.current_user is None:
            return None

        return self.current_user[2]

    def require_role(self, roles):
        if self.get_role() not in roles:
            QMessageBox.warning(
                self,
                "Доступ запрещён",
                "У вашей роли нет прав на это действие"
            )
            return False

        return True

    def open_model(self, model_id):

        if self.current_user is None:
            return

        try:
            model = get_model(self.conn, model_id)

            if model is None:
                QMessageBox.warning(
                    self, "Ошибка", "Модель не найдена"
                )
                return

            model_id, name, description, price, current_price = model

            sizes = get_sizes(self.conn, model_id)
            self.current_model_id = model_id

            self.model_name.setText(name)

            self.model_description.setText(
                description or "Описание отсутствует"
            )

            self.model_price.setText(
                f"Обычная цена: {price:.2f} руб.\n"
                f"Действующая цена: {current_price:.2f} руб."
            )

            if sizes:
                sizes_text = ", ".join(
                    str(row[0]) for row in sizes
                )

                self.model_sizes.setText(
                    f"Доступные размеры: {sizes_text}"
                )
            else:
                self.model_sizes.setText(
                    "Нет доступных размеров"
                )

            filename = IMAGE_MAP.get(model_id)
            pixmap = QPixmap()

            if filename:
                img_path = self.base_dir / "images" / filename
                pixmap.load(str(img_path))

            self.model_photo.clear()

            if pixmap.isNull():
                self.model_photo.setText("Нет фото")
            else:
                self.model_photo.setPixmap(
                    pixmap.scaled(
                        250, 250,
                        Qt.AspectRatioMode.KeepAspectRatio
                    )
                )
            role = self.get_role()

            self.buyButton.setVisible(
                role in ["Клиент", "Менеджер"]
            )

            self.buyButton.setEnabled(bool(sizes))

            self.buyButton.setText("Добавить в черновик")
            self.stack.setCurrentWidget(self.model_page)

        except Exception as e:
            QMessageBox.critical(
                self, "Ошибка БД", str(e)
            )

    def add_to_draft(self):
        if not self.require_role(["Клиент", "Менеджер"]):
            return

        try:
            stocks = get_stock(
                self.conn, self.current_model_id
            )

            if not stocks:
                QMessageBox.warning(
                    self, "Ошибка", "Нет товара в наличии"
                )
                return

            options = [
                f"{size} — в наличии {qty}"
                for stock_id, size, qty in stocks
            ]

            selected, ok = QInputDialog.getItem(
                self,
                "Добавление товара",
                "Выберите размер:",
                options,
                0,
                False
            )

            if not ok:
                return

            index = options.index(selected)
            stock_id, size, _ = stocks[index]
            already_added = sum(
                line.quantity for line in self.draft.lines
                if line.stock_id == stock_id
            )
            available = get_stock_quantity(self.conn, stock_id)
            remaining = available - already_added
            if remaining <= 0:
                QMessageBox.warning(
                    self, "Количество", "Больше пар этого размера добавить нельзя."
                )
                return

            quantity, ok = QInputDialog.getInt(
                self, "Количество",
                f"Размер {size}. На складе: {available}, в черновике: {already_added}.\n"
                f"Сколько добавить (от 1 до {remaining})?",
                1, 1, remaining
            )

            if not ok:
                return

            available_qty = get_stock_quantity(
                self.conn, stock_id
            )

            model = get_model(
                self.conn, self.current_model_id
            )

            if model is None:
                raise ValueError("Модель не найдена")

            model_id, name, description, price, current_price = model

            line = OrderLine(
                stock_id,
                name,
                size,
                current_price,
                quantity
            )

            self.draft.add_line(line, available_qty)

            self.refresh_draft()

            QMessageBox.information(
                self,
                "Успешно",
                f"Товар добавлен.\n"
                f"Сумма черновика: {self.draft.total():.2f} руб."
            )

        except Exception as e:
            QMessageBox.warning(
                self, "Ошибка добавления", str(e)
            )

    def back_to_catalog(self):
        self.stack.setCurrentWidget(self.catalog_page)


    def create_login_page(self):
        self.login_page = QWidget()

        layout = QVBoxLayout(self.login_page)

        title = QLabel("Вход в систему")

        self.loginCombo = QComboBox()
        self.loginCombo.setEditable(True)
        self.loginCombo.setInsertPolicy(
            QComboBox.InsertPolicy.NoInsert
        )

        users = get_users(self.conn)

        for login, in users:
            self.loginCombo.addItem(login)

        self.loginCombo.setCurrentIndex(-1)
        self.loginCombo.lineEdit().setPlaceholderText(
            "Выберите или введите логин"
        )

        login_button = QPushButton("Войти")
        login_button.clicked.connect(self.login_clicked)

        layout.addStretch()
        layout.addWidget(title)
        layout.addWidget(self.loginCombo)
        self.passwordEdit = QLineEdit()
        self.passwordEdit.setPlaceholderText("Пароль пользователя")
        self.passwordEdit.setEchoMode(QLineEdit.EchoMode.Password)
        self.passwordEdit.returnPressed.connect(self.login_clicked)
        layout.addWidget(self.passwordEdit)
        layout.addWidget(login_button)
        layout.addStretch()

        self.stack.addWidget(self.login_page)


    def login_clicked(self):

        login = self.loginCombo.currentText().strip()

        if not login:
            QMessageBox.warning(
                self, "Ошибка", "Введите логин"
            )
            return

        try:
            password = self.passwordEdit.text()
            self.passwordEdit.clear()
            user = get_user(self.conn, login, password)
        except Exception as e:
            QMessageBox.critical(self, "Ошибка БД", str(e))
            return

        if user is None:
            QMessageBox.warning(
                self, "Ошибка", "Неверный логин или пароль"
            )
            return

        self.current_user = user

        user_id, full_name, role = user

        self.userLabel.setText(
            f"{full_name} | Роль: {role}"
        )

        self.actionsLabel.setText(
            f"Права роли: {ROLE_ACTIONS.get(role, 'Не определены')}"
        )
        if not self.reset_catalog():
            self.current_user = None
            self.userLabel.clear()
            self.actionsLabel.clear()
            return

        self.ordersButton.setVisible(
            role in ["Менеджер", "Администратор"]
        )
        self.draftButton.setVisible(
            role in ["Клиент", "Менеджер"]
        )

        self.stack.setCurrentWidget(self.catalog_page)


    def create_card(self, model_id, name, category,
                    price, qty, current_price):

        card = QFrame()
        card.setFrameShape(QFrame.Shape.StyledPanel)

        layout = QHBoxLayout(card)
        text_layout = QVBoxLayout()

        name_label = QLabel(name)
        category_label = QLabel(category or "")

        price_label = QLabel(
            f"Обычная цена: {price:.2f} руб."
        )

        current_price_label = QLabel(
            f"Действующая цена: {current_price:.2f} руб."
        )

        stock_label = QLabel()

        if qty == 0:
            stock_label.setText("Нет в наличии (0)")
            stock_label.setStyleSheet("color: red")

        elif qty <= 5:
            stock_label.setText(f"Осталось мало ({qty})")
            stock_label.setStyleSheet("color: orange")

        else:
            stock_label.setText(f"В наличии ({qty})")
            stock_label.setStyleSheet("color: green")

        if current_price < price:
            font = price_label.font()
            font.setStrikeOut(True)
            price_label.setFont(font)

            current_price_label.setText(
                f"Действующая цена: {current_price:.2f} руб. (-25%)"
            )

            current_price_label.setStyleSheet(
                "color: green; font-weight: bold"
            )

        img_label = QLabel()
        img_label.setFixedSize(140, 140)
        img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        filename = IMAGE_MAP.get(model_id)
        pixmap = QPixmap()

        if filename:
            img_path = self.base_dir / "images" / filename
            pixmap.load(str(img_path))

        if pixmap.isNull():
            img_label.setText("Нет фото")
        else:
            img_label.setPixmap(
                pixmap.scaled(
                    140, 140,
                    Qt.AspectRatioMode.KeepAspectRatio
                )
            )

        text_layout.addWidget(name_label)
        text_layout.addWidget(category_label)
        text_layout.addWidget(stock_label)
        text_layout.addWidget(price_label)
        text_layout.addWidget(current_price_label)

        layout.addWidget(img_label)
        layout.addLayout(text_layout)


        details_button = QPushButton("Подробнее")

        details_button.clicked.connect(
            lambda checked=False, mid=model_id: self.open_model(mid)
        )

        text_layout.addWidget(details_button)

        return card

    def create_model_page(self):
        self.model_page = QWidget()

        layout = QVBoxLayout(self.model_page)

        back_button = QPushButton("Назад")
        back_button.clicked.connect(self.back_to_catalog)

        self.model_name = QLabel()

        self.model_photo = QLabel()
        self.model_photo.setFixedSize(250, 250)
        self.model_photo.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.model_description = QLabel()
        self.model_description.setWordWrap(True)

        self.model_price = QLabel()

        self.model_sizes = QLabel()

        layout.addWidget(back_button)
        layout.addWidget(self.model_name)
        layout.addWidget(self.model_photo)
        layout.addWidget(self.model_description)
        layout.addWidget(self.model_price)
        layout.addWidget(self.model_sizes)

        self.buyButton = QPushButton("Добавить в черновик")
        self.buyButton.clicked.connect(self.add_to_draft)

        layout.addWidget(self.buyButton)
        layout.addStretch()

        self.stack.addWidget(self.model_page)


    def clear_layout(self):
        while self.scroll_layout.count():
            item = self.scroll_layout.takeAt(0)
            widget = item.widget()

            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def load_catalog(self):
        try:
            rows = get_catalog(
                self.conn,
                self.searchEdit.text(),
                self.categoryCombo.currentData(),
                self.sortCombo.currentIndex()
            )

            self.clear_layout()

            if not rows:
                self.scroll_layout.addWidget(
                    QLabel("Ничего не найдено")
                )
                self.statusLabel.setText("Найдено моделей: 0")
                return True

            for row in rows:
                card = self.create_card(*row)
                self.scroll_layout.addWidget(card)

            self.statusLabel.setText(
                f"Найдено моделей: {len(rows)}"
            )
            return True

        except Exception as e:
            QMessageBox.critical(self, "Ошибка БД", str(e))
            return False

    def reset_catalog(self):
        self.categoryCombo.blockSignals(True)
        self.sortCombo.blockSignals(True)

        self.searchEdit.clear()
        self.categoryCombo.setCurrentIndex(0)
        self.sortCombo.setCurrentIndex(0)

        self.categoryCombo.blockSignals(False)
        self.sortCombo.blockSignals(False)

        return self.load_catalog()

    def logout(self):
        self.current_user = None

        self.current_model_id = None
        self.ordersButton.hide()

        self.userLabel.clear()
        self.actionsLabel.clear()

        self.clear_layout()

        self.loginCombo.setCurrentIndex(-1)
        self.loginCombo.clearEditText()

        self.stack.setCurrentWidget(self.login_page)

        self.draft.clear()
        self.refresh_draft()
        self.draftButton.hide()

    def cancel_draft(self):
        if not self.require_role(["Клиент", "Менеджер"]):
            return

        answer = QMessageBox.question(
            self,
            "Отмена",
            "Очистить черновик заказа?",
            QMessageBox.StandardButton.Yes |
            QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        self.draft.clear()
        self.refresh_draft()

        QMessageBox.information(
            self, "Отмена", "Черновик очищен"
        )

        self.stack.setCurrentWidget(self.catalog_page)

    def checkout_draft(self):
        if not self.require_role(["Клиент", "Менеджер"]):
            return

        if not self.draft.lines:
            QMessageBox.warning(
                self, "Ошибка", "Черновик пуст"
            )
            return

        user_id = self.current_user[0]

        try:
            if self.get_role() == "Менеджер":
                clients = get_clients(self.conn)

                if not clients:
                    raise ValueError("Нет клиентов")

                names = [
                    f"{name} (ID: {uid})"
                    for uid, name in clients
                ]

                selected, ok = QInputDialog.getItem(
                    self, "Клиент",
                    "Выберите покупателя:",
                    names, 0, False
                )

                if not ok:
                    return

                index = names.index(selected)
                user_id = clients[index][0]

            order_id = checkout_order(
                self.conn,
                user_id,
                self.draft.lines,
                created_by=self.current_user[0]
            )

        except Exception as e:
            QMessageBox.warning(
                self, "Ошибка оформления", str(e)
            )
            return

        self.draft.clear()
        self.refresh_draft()
        self.load_catalog()

        QMessageBox.information(
            self,
            "Успешно",
            f"Заказ № {order_id} оформлен"
        )

        self.stack.setCurrentWidget(self.catalog_page)

    def create_orders_page(self):
        self.orders_page = QWidget()

        layout = QVBoxLayout(self.orders_page)

        back_button = QPushButton("Назад")
        back_button.clicked.connect(self.back_to_catalog)

        layout.addWidget(back_button)
        layout.addWidget(QLabel("Список заказов"))

        self.orders_table = QTableWidget()
        self.orders_table.setColumnCount(4)

        self.orders_table.setHorizontalHeaderLabels(
            ["ID", "Покупатель", "Дата", "Сумма"]
        )

        layout.addWidget(self.orders_table)

        layout.addWidget(QLabel("Позиции заказа"))

        self.items_table = QTableWidget()
        self.items_table.setColumnCount(5)

        self.items_table.setHorizontalHeaderLabels(
            ["ID", "Модель", "Размер", "Количество", "Цена"]
        )

        layout.addWidget(self.items_table)

        for table in [self.orders_table, self.items_table]:
            table.setSelectionBehavior(
                QAbstractItemView.SelectionBehavior.SelectRows
            )

            table.setSelectionMode(
                QAbstractItemView.SelectionMode.SingleSelection
            )

            table.setEditTriggers(
                QAbstractItemView.EditTrigger.NoEditTriggers
            )

        self.orders_table.itemSelectionChanged.connect(
            self.load_order_items
        )

        self.newOrderButton = QPushButton("Новый заказ")
        self.newOrderButton.clicked.connect(self.back_to_catalog)
        self.changeDateButton = QPushButton("Изменить дату")
        self.changeDateButton.clicked.connect(
            self.change_selected_date
        )

        self.deleteItemButton = QPushButton("Удалить позицию")
        self.deleteItemButton.clicked.connect(
            self.delete_selected_item
        )

        self.deleteOrderButton = QPushButton("Удалить заказ")
        self.deleteOrderButton.clicked.connect(
            self.delete_selected_order
        )

        buttons = QHBoxLayout()

        buttons.addWidget(self.newOrderButton)
        buttons.addWidget(self.changeDateButton)
        buttons.addWidget(self.deleteItemButton)
        buttons.addWidget(self.deleteOrderButton)

        layout.addLayout(buttons)

        self.stack.addWidget(self.orders_page)


    def closeEvent(self, event):
        self.conn.close()
        super().closeEvent(event)


if __name__ == "__main__":


    app = QApplication(sys.argv)

    host, ok = QInputDialog.getText(
        None, "Подключение", "Сервер:",
        text="localhost"
    )
    if not ok:
        sys.exit()

    port, ok = QInputDialog.getInt(
        None, "Подключение", "Порт:",
        5432, 1, 65535
    )
    if not ok:
        sys.exit()

    dbname, ok = QInputDialog.getText(
        None, "Подключение", "База данных:",
        text="shoe47_clean"
    )
    if not ok:
        sys.exit()

    user, ok = QInputDialog.getText(
        None, "Подключение", "Пользователь:",
        text="postgres"
    )
    if not ok:
        sys.exit()

    password, ok = QInputDialog.getText(
        None, "Подключение", "Пароль:",
        echo=QLineEdit.EchoMode.Password
    )
    if not ok:
        sys.exit()

    start = perf_counter()
    try:
        conn = get_connection(
            host, port, dbname, user, password
        )
    except Exception as e:
        QMessageBox.critical(None, "Ошибка подключения", str(e))
        sys.exit(1)

    window = CatalogWindow(conn)

    if not window.loaded:
        conn.close()
        sys.exit(1)

    window.show()
    app.processEvents()

    print(f"Время запуска: {perf_counter() - start:.2f} сек.")

    sys.exit(app.exec())
