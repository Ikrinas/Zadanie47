class OrderLine:
    def __init__(self, stock_id, model, size, price, quantity):
        if type(quantity) is not int or quantity <= 0:
            raise ValueError(
                "Количество должно быть положительным целым числом"
            )

        self.stock_id = stock_id
        self.model = model
        self.size = size
        self.price = price
        self.quantity = quantity

    def subtotal(self):
        return self.price * self.quantity


class Order:
    def __init__(self):
        self.lines = []

    def add_line(self, line, available_qty):
        if type(line.quantity) is not int or line.quantity <= 0:
            raise ValueError(
                "Количество должно быть положительным целым числом"
            )

        existing_line = None

        for item in self.lines:
            if item.stock_id == line.stock_id:
                existing_line = item
                break

        already_added = (
            existing_line.quantity if existing_line is not None else 0
        )

        new_quantity = already_added + line.quantity

        if new_quantity > available_qty:
            remaining = max(0, available_qty - already_added)

            raise ValueError(
                f"Недостаточно товара. Можно добавить ещё: {remaining}"
            )

        if existing_line is not None:
            existing_line.quantity = new_quantity
        else:
            self.lines.append(line)

    def total(self):
        return sum(line.subtotal() for line in self.lines)

    def remove_line(self, stock_id):
        for line in self.lines:
            if line.stock_id == stock_id:
                self.lines.remove(line)
                return

    def clear(self):
        self.lines.clear()
