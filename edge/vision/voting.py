from collections import Counter, deque


class FoodVote:
    """최근 window 프레임 중 needed 프레임 이상 잡히면 한 번만 확정한다.

    확정 뒤에는 화면에서 음식이 window 프레임 동안 사라져야 다음 인식을 시작한다.
    """

    def __init__(self, window=5, needed=3):
        self.frames, self.needed, self.locked = deque(maxlen=window), needed, False

    def update(self, foods):
        self.frames.append(frozenset(foods))
        if self.locked:
            if len(self.frames) == self.frames.maxlen and not any(self.frames):
                self.locked = False
            return None
        votes = Counter(f for frame in self.frames for f in frame).most_common(1)
        if votes and votes[0][1] >= self.needed:
            self.locked = True
            self.frames.clear()
            return votes[0][0]
        return None
