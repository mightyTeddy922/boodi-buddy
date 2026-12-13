import queue


class FakeLink:
    """Arduino 없이 개발할 때 쓰는 가짜 링크."""

    def __init__(self):
        self.events, self.sent = queue.Queue(), []

    def send(self, cmd, *args):
        self.sent.append((cmd, *args))
        return True


class FakeDetector:
    def __init__(self):
        self.foods = set()

    def read(self):
        return set(self.foods), False
