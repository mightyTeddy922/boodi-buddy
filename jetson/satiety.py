"""한 게임 런타임에서 캐릭터별로 연결 중인 시간과 알림 상태를 유지한다."""

from collections.abc import Callable
from time import monotonic_ns

from jetson.runtime_store import Pet
from llm import thresholds as limits

# 수면 120초를 1점으로 환산한다. 평상시는 두 배, 산책 중에는 네 배다.
POINT_NS = 120 * 1_000_000_000


def tick_condition(pet: Pet) -> str | None:
    """학습 규칙과 같은 순서로, 확인할 상태가 있는지만 판단한다."""
    if pet.satiety < limits.HUNGRY_BELOW:
        return "hungry"
    if pet.energy < limits.TIRED_BELOW:
        return "tired"
    if pet.happiness < limits.SULKY_BELOW:
        return "unhappy"
    return None


class SatietyClock:
    def __init__(self, now_ns: Callable[[], int] = monotonic_ns) -> None:
        self._now_ns = now_ns
        self._last_ns = now_ns()
        self._units: dict[int, int] = {}
        self._notified: dict[int, str] = {}
        self._pending: set[int] = set()
        self.pet: Pet | None = None
        self.walking = False

    def _advance(self) -> None:
        now = self._now_ns()
        if self.pet is not None:
            key = self.pet.pet_id
            rate = 4 if self.walking else 1 if self.pet.sleeping else 2
            self._units[key] = self._units.get(key, 0) + (now - self._last_ns) * rate
        self._last_ns = now

    def observe(self, pet: Pet | None, walking: bool = False) -> None:
        """이전 상태의 경과분을 먼저 적립한다. 연결 종료 시에는 None으로 멈춘다."""
        self._advance()
        if (pet and self.pet and self.pet.pet_id == pet.pet_id
                and self.pet.satiety == 0 and pet.satiety > 0):
            # 이미 빈 상태에서 흐른 시간으로 새 식사 직후에 차감하지 않는다.
            self._units[pet.pet_id] = 0
        self.pet, self.walking = pet, walking
        if pet is None:
            return
        key = pet.pet_id
        condition = tick_condition(pet)
        if condition != self._notified.get(key):
            self._notified.pop(key, None)
        if condition is None:
            self._pending.discard(key)

    def due(self) -> int:
        self._advance()
        return self._units[self.pet.pet_id] // POINT_NS if self.pet else 0

    def committed(self, pet: Pet, points: int) -> None:
        """DB 반영이 끝난 구간만 소비한다. 0점 아래로 내려갈 몫은 이월하지 않는다."""
        self._units[pet.pet_id] -= points * POINT_NS
        self.observe(pet, self.walking)
        if tick_condition(pet) and pet.pet_id not in self._notified:
            self._pending.add(pet.pet_id)

    def alert_due(self) -> bool:
        return bool(self.pet and self.pet.pet_id in self._pending
                    and not self.pet.sleeping and not self.walking)

    def take_alert(self) -> str | None:
        if self.pet is None or not self.alert_due():
            return None
        key = self.pet.pet_id
        self._pending.remove(key)
        condition = tick_condition(self.pet)
        if condition:
            self._notified[key] = condition
        return condition
