"""메뉴는 Jetson이 가진다. Arduino는 입력(U/D/L/R/OK)만 보내고 4줄 글자를 그린다."""

MAIN = ("FEED", "STATUS", "SLEEP", "SHOP", "BREED")
ROWS = 4


class Menu:
    def __init__(self, shop):
        self.shop = shop
        self.page, self.index = "main", 0

    def items(self, partners=()):
        if self.page == "shop":
            return [f"{i['label']} {i['price']}" for i in self.shop]
        if self.page == "breed":
            return [f"PARTNER {n + 1}" for n in range(len(partners))]
        return list(MAIN)

    def key(self, key, partners=()):
        """선택이 확정되면 (동작, 값), 아니면 None."""
        items = self.items(partners)
        if key in ("U", "D") and items:
            self.index = (self.index + (1 if key == "D" else -1)) % len(items)
        elif key == "L":
            self.page, self.index = "main", 0
        elif key == "OK" and items:
            i = self.index
            if self.page == "shop":
                return "buy", self.shop[i]
            if self.page == "breed":
                return "breed", partners[i]
            name = MAIN[i].lower()
            if name in ("shop", "breed"):
                self.page, self.index = name, 0
            else:
                return name, None
        return None

    def lines(self, partners=()):
        items = self.items(partners)
        top = min(max(0, self.index - ROWS + 1), max(0, len(items) - ROWS))
        rows = [("> " if top + n == self.index else "  ") + t for n, t in enumerate(items[top:top + ROWS])]
        return rows + [""] * (ROWS - len(rows))
