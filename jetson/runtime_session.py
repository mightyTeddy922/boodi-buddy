"""한 BLE 연결에서 순서대로 게임 이벤트를 처리한다."""

import asyncio
import sqlite3
import threading
from dataclasses import dataclass, replace
from time import monotonic, monotonic_ns
from uuid import uuid4
from collections.abc import Awaitable, Callable, Mapping
from typing import Literal

from simulator.ble_codec import (
    CHARACTER_MENU, Command, CommandCode, EventCode, MenuId, WalkAssembler, WalkSummary, encode_command, parse_event,
)

from jetson.runtime_store import CommandIds, Pet, RuntimeStore
from jetson.runtime_status import PLAY_WAIT_MS, STATUS_FILE, WALK_ZONES, FailedFoodPhoto, write_runtime_status
from jetson.satiety import SatietyClock
from jetson.vision_result import VisionResult, VisionUnavailable
from llm import thresholds as T

Payload = Mapping[str, int | str | bool | float | list[str]]
Publish = Callable[[str, Payload], None]
Log = Callable[..., None]
Outcome = Literal["success", "failed", "unknown"]
PENDING = "pending"  # 큐 신호: DB에 접수된 웹 요청이 있다 (요청 자체는 DB가 보관)
TICK = "tick"
EXPIRED_TEXT = "기기와 연결되지 않아 요청을 처리하지 못했습니다."


@dataclass
class PlayWindow:
    cmd_id: int
    shake: asyncio.Future[bool]
    started_ns: int | None = None


class PendingBell:
    """웹 접수 스레드(command_processor)에서 현재 BLE 세션에 'pending 요청 있음'을 알린다.

    세션이 없으면(장치 미연결) 아무것도 하지 않는다. 다음 연결이 시작될 때 DB의 pending을 다시 확인한다.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._session: "GameSession | None" = None

    def attach(self, loop: asyncio.AbstractEventLoop, session: "GameSession") -> None:
        with self._lock:
            self._loop, self._session = loop, session

    def detach(self, session: "GameSession") -> None:
        with self._lock:
            if self._session is session:
                self._loop, self._session = None, None

    def ring(self, event_id: str | None = None) -> bool:
        """command_processor의 notify(event_id) 콜백으로 그대로 쓴다. 알림만 예약하고 실행은 세션이 한다."""
        with self._lock:
            loop, session = self._loop, self._session
        if loop is None or session is None or loop.is_closed():
            return False
        loop.call_soon_threadsafe(session.notify_pending)
        return True

    def camera_session(self) -> str | None:
        """밥 주기와 산책 시작에 공통으로 쓰는 대기 중인 BLE 연결 ID."""
        with self._lock:
            session = self._session
            if not session or session.closed or not session.connected or session.walking:
                return None
            return session._session_id

    def walk_target(self) -> tuple[str, int] | None:
        """종료 요청을 접수한 연결과 산책을 함께 식별한다."""
        with self._lock:
            session = self._session
            if not session or session.closed or not session.connected or not session.walking:
                return None
            walk_id = session.walk_id
            return (session._session_id, walk_id) if walk_id else None

    def food_photo(self, photo_id: str) -> bytes | None:
        """현재 세션의 음식 또는 아직 만료되지 않은 실패 사진만 읽는다."""
        with self._lock:
            session = self._session
            if session is None or session.closed or not session.connected:
                return None
            failed = session.failed_photo
            if failed and failed.photo_id == photo_id and failed.active():
                return failed.jpeg
            vision = session.vision
            return vision.photo if vision and vision.photo_id == photo_id else None


class GameSession:
    def __init__(self, store: RuntimeStore, ids: CommandIds, places: dict[int, str],
                 ack_timeout: float, publish: Publish, log: Log,
                 detect: Callable[[], Awaitable[VisionResult | None]] | None = None,
                 ai=None, ai_extra_events: bool = False, env_cooldown: float = 60.0,
                 env_max_age: float | None = None, pending_ttl: float = 0.0,
                 satiety: SatietyClock | None = None) -> None:
        self._store: RuntimeStore = store
        self._ids: CommandIds = ids
        self._places: dict[int, str] = places
        self._walk: WalkAssembler = WalkAssembler(frozenset(places))
        self._timeout: float = ack_timeout
        self._publish: Publish = publish
        self._log: Log = log
        self._detect: Callable[[], Awaitable[VisionResult | None]] | None = detect
        self._queue: asyncio.Queue[tuple[EventCode, tuple[int, ...], int] | bytes | str | None] = asyncio.Queue(64)
        self._sequence: int | None = None
        self._waiting: tuple[int, asyncio.Future[int | None]] | None = None
        self._walk_pending = False
        self.walking = False
        self.walk_id: int | None = None
        self._progress: dict[str, int | str] | None = None
        self._pet_id: int | None = None
        self._play: PlayWindow | None = None
        self._pending_action: tuple[str, int] | None = None
        self._display: dict[str, str | int] | None = None
        self._ai = ai
        self._ai_extra_events = ai_extra_events
        self._env_cooldown = env_cooldown
        self._env_signature = None
        self._env_last_ai = float("-inf")
        self._session_id = uuid4().hex
        self.closed: bool = False
        self.connected: bool = False
        self.environment: dict[str, float] | None = None
        self.environment_at: float | None = None
        self._env_max_age = env_max_age
        self._pending_ttl = pending_ttl
        self._pending_flag = False
        self._satiety = satiety or SatietyClock()
        self._tick_queued = False
        self.vision: VisionResult | None = None
        self.failed_photo: FailedFoodPhoto | None = None

    def fresh_environment(self) -> dict[str, float] | None:
        """AI 판단에 쓸 온습도. 마지막 수신이 env_max_age초보다 오래되면 None(입력 없음)으로 본다."""
        if self.environment is None or self._env_max_age is None:
            return self.environment
        if self.environment_at is None or monotonic() - self.environment_at > self._env_max_age:
            self._log("env_stale", "rejected", "온습도 값이 오래되어 AI 판단에 쓰지 않습니다.",
                      age=None if self.environment_at is None else round(monotonic() - self.environment_at, 1))
            return None
        return self.environment

    def notify_pending(self) -> None:
        """이벤트 루프 스레드에서 호출. 큐가 가득 차도 BLE 세션을 끊지 않고 다음 이벤트 뒤에 처리한다."""
        if self.closed or self._pending_flag:
            return
        self._pending_flag = True
        try:
            self._queue.put_nowait(PENDING)
        except asyncio.QueueFull:
            pass

    def notify_tick(self) -> None:
        """상태 점검 루프는 신호만 넣는다. DB, 추론, BLE 처리는 단일 게임 큐에서 한다."""
        if not self.connected or self.closed or self._tick_queued:
            return
        can_alert = self._ai is not None and self._ai_extra_events and self._satiety.alert_due()
        if not self._satiety.due() and not can_alert:
            return
        try:
            self._queue.put_nowait(TICK)
            self._tick_queued = True
        except asyncio.QueueFull:
            pass  # 다음 점검 때 경과 시간을 합산한다.

    def update_status(self) -> None:
        if self.failed_photo and not self.failed_photo.active():
            self.failed_photo = None
        write_runtime_status(self._store.directory / STATUS_FILE, True, self.connected and not self.closed,
                             self.environment, self.vision, walking=self.walking, action=self._display,
                             failed_photo=self.failed_photo, progress=self._progress)

    def _display_changed(self) -> None:
        # 상태 파일 오류가 BLE 완료 응답이나 보상 처리를 가로막지 않게 한다.
        try:
            self.update_status()
        except OSError as error:
            self._log("display_status_error", "failure", "화면 상태 저장 실패", error_type=type(error).__name__)

    def _set_walking(self, active: bool) -> None:
        if not active:
            self.walk_id = self._progress = None
        if self.walking != active:
            self.walking = active
            self._satiety.observe(self._satiety.pet, active)
            self._publish_walk_status()

    def _publish_walk_status(self) -> None:
        self._display_changed()
        self._publish("boodi/system/status", {"online": True, "arduino_connected": self.connected,
                                               "walking": self.walking, **(self._progress or {})})

    def close(self) -> None:
        if self.connected:
            self._satiety.observe(None)
        self.closed = True
        self.connected = False
        self.walking = False
        self.walk_id = self._progress = None
        self._display = None
        self.environment = None
        self.environment_at = None
        self.vision = None
        self.failed_photo = None
        if self._play and not self._play.shake.done():
            self._play.shake.set_result(False)
        if self._waiting and not self._waiting[1].done():
            self._waiting[1].set_result(None)
        if not self._queue.full():
            self._queue.put_nowait(None)

    def _enqueue(self, packet: tuple[EventCode, tuple[int, ...], int] | bytes) -> None:
        if not self.closed:
            try:
                self._queue.put_nowait(packet)
            except asyncio.QueueFull:
                self._log("ble_queue_full", "failure", "BLE 수신 큐가 가득 찼습니다.")
                self.close()

    def receive_event(self, packet: bytes) -> None:
        if self.closed:
            return
        try:
            seq, code, args = parse_event(packet)
        except ValueError:
            self._log("ble_event_invalid", "rejected", "잘못된 BLE 이벤트를 폐기했습니다.")
            return
        if self._sequence is not None:
            distance: int = (seq - self._sequence) & 0xffff
            if not 0 < distance < 0x8000:
                return
            if distance != 1:
                self._log("ble_sequence_gap", "failure", "BLE 이벤트 순번이 건너뛰었습니다.", seq=seq)
        self._sequence = seq
        if code == EventCode.PLAY_SHAKE:
            # 일반 SHAKE와 구분하고 이전 요청, 중복 알림, 시작 ACK 전의 신호는 무시한다.
            play = self._play
            if (play and play.cmd_id == args[0] and play.started_ns is not None
                    and monotonic_ns() - play.started_ns < PLAY_WAIT_MS * 1_000_000
                    and not play.shake.done()):
                play.shake.set_result(True)
            return
        if code == EventCode.ACTION_STARTED:
            # 화면 표시는 ACK를 기다리는 동안 즉시 전달한다. 완료 처리는 EXEC_ACK 전용이다.
            if (self._waiting and self._waiting[0] == args[0] and not self._waiting[1].done()
                    and self._pending_action and self._pet_id is not None and self._display is None):
                event_id, row = self._pending_action
                self._display = {"event_id": event_id, "pet_id": self._pet_id, "cmd_id": args[0],
                                 "animation_id": row, "started_ns": monotonic_ns()}
                self._display_changed()
                self._publish("boodi/chat/out", {"event_id": event_id, "phase": "started"})
            return
        if code == EventCode.EXEC_ACK:
            if self._waiting and self._waiting[0] == args[0] and not self._waiting[1].done():
                if self._play and self._play.cmd_id == args[0] and args[1] == 0:
                    self._play.started_ns = monotonic_ns()
                self._waiting[1].set_result(args[1])
            else:
                self._log("ble_ack_unmatched", "rejected", "대기 중인 명령과 다른 ACK입니다.", cmd_id=args[0])
            return
        self._enqueue((code, args, seq))

    def receive_walk(self, packet: bytes) -> None:
        self._enqueue(packet)

    async def _command(self, write: Callable[[bytes], Awaitable[None]], code: CommandCode,
                       args: tuple[int, ...], *, command_id: int | None = None,
                       event_id: str | None = None) -> Outcome:
        if command_id is None:
            command_id = await asyncio.to_thread(self._ids.next)
        acknowledgement: asyncio.Future[int | None] = asyncio.get_running_loop().create_future()
        self._waiting = (command_id, acknowledgement)
        if code == CommandCode.ACTION and event_id:
            self._pending_action = (event_id, args[0])
        result: int | None = None
        try:
            if not self.closed:
                await asyncio.wait_for(write(encode_command(Command(command_id, code, args))), self._timeout)
                self._log("ble_gatt_write", "success", "GATT Write 응답을 받았습니다.", cmd_id=command_id)
                result = await asyncio.wait_for(acknowledgement, self._timeout)
        except (asyncio.TimeoutError, ConnectionError):
            self._log("ble_command_unconfirmed", "failure", "장치 실행을 확인할 수 없습니다.", cmd_id=command_id)
        finally:
            self._waiting = None
            self._pending_action = None
            if self._display is not None:
                self._display = None
                self._display_changed()
        if result is None:
            self.close()
            return "unknown"
        success: bool = result == 0
        self._log("ble_command_ack", "success" if success else "failure", "실행 ACK를 받았습니다.", cmd_id=command_id)
        return "success" if success else "failed"

    async def _sync(self, write: Callable[[bytes], Awaitable[None]], pet: Pet) -> bool:
        outcome: Outcome = await self._command(write, CommandCode.STATE, pet.device_state())
        if outcome != "success":
            self.close()
        elif not self.closed:
            self._pet_id = pet.pet_id
            self._satiety.observe(pet, self.walking)
        return outcome == "success" and not self.closed

    async def _tick(self, write: Callable[[bytes], Awaitable[None]]) -> None:
        clock = self._satiety
        points = clock.due()
        if points and self._pet_id is not None:
            pet, loss = await asyncio.to_thread(self._store.decay_satiety, self._pet_id, points)
            clock.committed(pet, points)
            if self.closed:
                clock.observe(None)
            if loss:
                self._log("satiety_decay", "success", "포만감 감소를 반영했습니다.",
                          pet_id=pet.pet_id, loss=loss, satiety=pet.satiety)
                self._publish("boodi/pet/state", pet.mqtt_state())
                if self.closed or not await self._sync(write, pet):
                    return
        if (self.closed or self._ai is None or not self._ai_extra_events or self._walk_pending
                or not clock.alert_due() or self.fresh_environment() is None):
            return
        condition = clock.take_alert()
        if condition:
            await self._ai_event(write, TICK, condition)

    async def _action(self, write: Callable[[bytes], Awaitable[None]], pet: Pet, sequence: int,
                      kind: str, args: tuple[int, ...], vision: VisionResult | None = None) -> None:
        command_id: int = await asyncio.to_thread(self._ids.next)
        event_id: str = await asyncio.to_thread(
            self._store.start_action, pet.pet_id, command_id, sequence, kind, vision, animation_id=args[0],
        )
        outcome: Outcome = await self._command(write, CommandCode.ACTION, args, command_id=command_id,
                                              event_id=event_id)
        text: str = await asyncio.to_thread(self._store.finish_action, event_id, kind, outcome, vision)
        self._publish("boodi/chat/out", {"event_id": event_id, "text": text})

    async def _ai_event(self, write, event: str, sequence: int | str, **data) -> None:
        """게임기 이벤트(먹이·흔들기·환경·산책)를 새 이벤트로 기록하고 AI 경로로 실행한다."""
        if self.closed or self._ai is None:
            return
        event_id = f"nano-{self._session_id}-{event}-{sequence}-{uuid4().hex}"
        await self._ai_run(write, event_id, self._ai.run_event, event_id, event,
                           environment=self.fresh_environment(), walking=self._walk_pending, **data)

    async def _drain_pending(self, write) -> None:
        """DB에 접수된 웹 요청을 접수 순서대로 이 BLE 세션에서 한 건씩 실행한다."""
        self._pending_flag = False
        if self.closed or self._ai is None:
            return
        expired = await asyncio.to_thread(self._ai.expire_pending, self._pending_ttl) if self._pending_ttl > 0 else []
        for event_id, request_id in expired:
            self._log("web_request_expired", "rejected", "오래된 웹 요청을 실행하지 않고 닫았습니다.", event_id=event_id)
            self._publish("boodi/chat/out", {"event_id": event_id, "request_id": request_id,
                                             "execution_status": "failed", "text": EXPIRED_TEXT})
        loop = asyncio.get_running_loop()

        def capture_food():
            return asyncio.run_coroutine_threadsafe(self._capture_food(), loop).result()

        for event_id in await asyncio.to_thread(self._ai.pending_events):
            if self.closed:
                return
            await self._ai_run(write, event_id, self._ai.run_pending_event, event_id,
                               camera_session=self._session_id, capture_food=capture_food, walk_id=self.walk_id,
                               environment=self.fresh_environment(), walking=self._walk_pending)

    async def _invite_play(self, write, event_id: str, cmd_id: int) -> dict:
        """시작 ACK와 사용자 입력의 제한 시간을 분리한다. BLE 알림은 계속 수신한다."""
        play = PlayWindow(cmd_id, asyncio.get_running_loop().create_future())
        self._play = play
        try:
            status = await self._command(write, CommandCode.PLAY_WAIT, (), command_id=cmd_id)
            if status != "success" or self.closed or play.started_ns is None:
                return {"status": "unknown" if self.closed else status, "cmd_id": cmd_id}
            self._display = {"event_id": event_id, "pet_id": self._pet_id, "cmd_id": cmd_id,
                             "animation_id": 6, "started_ns": play.started_ns, "play_wait": True}
            self._display_changed()
            self._publish("boodi/chat/out", {"event_id": event_id, "phase": "started"})
            remaining = PLAY_WAIT_MS / 1000 - (monotonic_ns() - play.started_ns) / 1e9
            try:
                shaken = await asyncio.wait_for(play.shake, remaining)
            except asyncio.TimeoutError:
                shaken = False
            if self.closed:
                return {"status": "unknown", "cmd_id": cmd_id}
            return {"status": status, "cmd_id": cmd_id, "play_result": "shaken" if shaken else "timeout"}
        finally:
            self._play = None
            self._display = None
            self._display_changed()

    async def _ai_run(self, write, event_id: str, run, *args, **kwargs) -> None:
        """동기 AI/SQLite를 워커에서, BLE Write·ACK는 원래 이벤트 루프에서 처리한다.

        run()은 완료까지 다음 게임 이벤트를 꺼내지 않는다. EXEC_ACK는 receive_event에서
        즉시 처리하므로 교착하지 않는다. 종료 시에도 워커가 끝날 때까지 새 세션을 시작하지 않는다.
        """
        loop = asyncio.get_running_loop()

        async def command(code, args):
            if self.closed:
                return {"status": "unknown", "cmd_id": None}
            command_id = await asyncio.to_thread(self._ids.next)
            if code == CommandCode.PLAY_WAIT:
                return await self._invite_play(write, event_id, command_id)
            outcome = await self._command(write, code, args, command_id=command_id, event_id=event_id)
            if code == CommandCode.STATE and outcome != "success":
                self.close()  # 재연결 시 DB에서 확정된 상태를 다시 동기화
            return {"status": outcome, "cmd_id": command_id}

        def send(code, args):
            return asyncio.run_coroutine_threadsafe(command(code, args), loop).result()

        # MQTT 발행도 기존 런타임과 같은 이벤트 루프에서 처리한다.
        def publish(topic, payload):
            loop.call_soon_threadsafe(self._publish, topic, payload)

        worker = asyncio.create_task(asyncio.to_thread(
            run, *args, send, publish=publish, is_active=lambda: not self.closed, **kwargs))
        try:
            rec = await asyncio.shield(worker)
        except asyncio.CancelledError:
            self.close()
            await asyncio.gather(worker, return_exceptions=True)
            raise
        # AI 경로는 _sync를 거치지 않고 STATE를 보낸다. 수면 속도와 알림 재진입을 맞춘다.
        if not self.closed and any(p["code"] == CommandCode.STATE for p in rec.get("transport_results", ())):
            pet = await asyncio.to_thread(self._store.state)
            if not self.closed:
                self._satiety.observe(pet, self.walking)
        report = rec.get("report") or {}
        self._log("ai_event", "success" if rec.get("db_status") == "success" else "failure",
                  "AI 이벤트 처리 결과", event_id=rec.get("event_id"),
                  validation_status=rec.get("validation_status"), execution_status=rec.get("db_status"),
                  expected_rule=rec.get("expected_rule"), latency_ms=rec.get("latency_ms"),
                  duplicate=rec.get("duplicate", False), report_source=report.get("source"),
                  report_latency_ms=report.get("latency_ms"))

    async def _capture_food(self) -> tuple[dict | None, str | None]:
        if self.closed or not self.connected or self._walk_pending:
            return None, "camera_unavailable"
        self.vision = None
        self._display_changed()
        result: VisionResult | None = None
        input_error = None
        if self._detect is not None:
            try:
                result = await self._detect()
            except VisionUnavailable:
                input_error = "vision_unavailable"
                self._log("vision_unavailable", "failure", "음식 인식 서비스에서 응답을 받지 못했습니다.")
        if self.closed:
            return None, "camera_disconnected"
        # 기존 웹/상태 파일은 확정된 단일 음식만 표시한다. Guard에는 multiple/person도 전달한다.
        self.vision = result if result is not None and result.confirmed else None
        if result is None or not result.confirmed or result.conf < T.LOW_CONF:
            # 재시도에 성공해도 직전 실패를 볼 수 있다. 실패 사진은 자동으로 표시하지 않는다.
            self.failed_photo = None
            if result and result.photo and result.photo_id:
                reason = {None: "unconfirmed", "multiple": "multiple"}.get(result.food, "low_confidence")
                self.failed_photo = FailedFoodPhoto(result.photo_id, result.photo, reason)
                if self.vision is not None:
                    self.vision = replace(result, photo=None, photo_id=None)
        self._display_changed()
        if self.vision is not None:
            self._publish("boodi/ai/vision", self.vision.payload())
        if self._detect is None:
            input_error = "vision_not_configured"
        return result.detection_payload() if result else None, input_error

    async def _feed(self, write: Callable[[bytes], Awaitable[None]], pet: Pet, sequence: int) -> None:
        vision, input_error = await self._capture_food()
        if self.closed:
            return
        if self._ai is not None:
            await self._ai_event(write, "food_seen", sequence, vision=vision, input_error=input_error)
        else:
            await self._action(write, pet, sequence, "feed", (5, 2, 2), self.vision)

    async def _event(self, write: Callable[[bytes], Awaitable[None]], code: EventCode,
                     args: tuple[int, ...], sequence: int) -> None:
        if code == EventCode.WALK_PROGRESS:
            walk_id, seconds, zone = args
            if self.walk_id is not None and self.walk_id != walk_id:
                return
            self.walk_id = walk_id
            self._progress = {"walk_seconds": seconds, "walk_zone": WALK_ZONES[zone]}
            self._walk_pending = True
            if self.walking:
                self._publish_walk_status()
            else:
                self._set_walking(True)
            return
        if code in (EventCode.MENU_SELECT, EventCode.SHAKE):
            self._log("ble_input", "success", "게임기 입력을 수신했습니다.", seq=sequence,
                      source=MenuId(args[0]).name if code == EventCode.MENU_SELECT else "SHAKE")
        if code == EventCode.ENV:
            environment: dict[str, float] = {"temp": args[0] / 10, "humidity": args[1] / 10}
            self.environment = environment
            self.environment_at = monotonic()
            self._publish("boodi/sensor/env", environment)
            if self._ai is not None and self._ai_extra_events and not self._walk_pending:
                signature = (environment["temp"] >= T.HOT_TEMP, environment["humidity"] >= T.HUMID,
                             environment["temp"] <= T.COLD_TEMP)
                if self._env_signature is None:
                    self._env_signature = signature  # 초기 센서 수신은 환경 변화가 아니다.
                elif signature != self._env_signature and monotonic() - self._env_last_ai >= self._env_cooldown:
                    self._env_signature = signature
                    self._env_last_ai = monotonic()
                    await self._ai_event(write, "env_change", sequence)
        elif code == EventCode.SHAKE:
            ai_shake = self._ai is not None and self._ai_extra_events and not self._walk_pending
            prev: Pet | None = await asyncio.to_thread(self._store.state) if ai_shake else None
            pet: Pet | None = await asyncio.to_thread(self._store.shake)
            if ai_shake:
                # 기존 흔들기 보상(+5, 깨어 있을 때만)은 엔진이 소유한다. 보고에는 보상 전후 값을 전달한다.
                if pet is not None:
                    self._publish("boodi/pet/state", pet.mqtt_state())
                    if not await self._sync(write, pet):
                        return
                extra = {"shake_happiness": [prev.happiness, pet.happiness]} if prev and pet else None
                await self._ai_event(write, "shake", sequence, report_extra=extra)
            elif pet is not None:
                self._publish("boodi/pet/state", pet.mqtt_state())
                try:
                    await self._action(write, pet, sequence, "shake", (6, 0, 0))
                finally:
                    if not self.closed:
                        await self._sync(write, pet)
        elif args == (MenuId.FEED,):
            current: Pet = await asyncio.to_thread(self._store.state)
            if self._ai is not None:
                if not self._walk_pending:
                    await self._feed(write, current, sequence)
            elif not current.sleeping:
                await self._feed(write, current, sequence)
        elif args == (MenuId.WAKE,):
            awake: Pet = await asyncio.to_thread(self._store.wake)
            self._publish("boodi/pet/state", awake.mqtt_state())
            await self._sync(write, awake)
        elif args == (MenuId.STATUS,):
            await self._sync(write, await asyncio.to_thread(self._store.state))
        elif args == (MenuId.WALK,):
            self._walk_pending = True
            self._set_walking(True)
        elif args[0] in CHARACTER_MENU:
            if self._walk_pending:
                raise ValueError("산책이 정산되기 전에는 캐릭터를 바꿀 수 없습니다.")
            pet = await asyncio.to_thread(self._store.select_character, CHARACTER_MENU[MenuId(args[0])])
            self.vision = None
            self.failed_photo = None
            self._display_changed()
            self._publish("boodi/pet/state", pet.mqtt_state())
            await self._sync(write, pet)
        elif args == (MenuId.SLEEP,):
            if self._walk_pending:
                raise ValueError("산책이 정산되기 전에는 재울 수 없습니다.")
            asleep: Pet = await asyncio.to_thread(self._store.sleep)
            self._publish("boodi/pet/state", asleep.mqtt_state())
            await self._sync(write, asleep)

    async def _settle(self, write: Callable[[bytes], Awaitable[None]], packet: bytes) -> None:
        summary: WalkSummary | None = self._walk.receive(packet)
        if summary and self.walk_id is not None and summary.session_id != self.walk_id:
            return
        # 화면을 닫기 전에 같은 산책의 누적 초만 복귀 대사에 넘긴다.
        seconds = None
        if summary and self.walk_id == summary.session_id and self._progress:
            seconds = self._progress.get("walk_seconds")
        self._walk_pending = True
        self._set_walking(False)
        if summary is None:
            return
        session_id: str = f"{summary.session_id:016x}"
        places: tuple[str, ...] = tuple(sorted(self._places[code] for code in summary.places))
        pet, gain = await asyncio.to_thread(self._store.settle_walk, session_id, summary.minutes, places)
        self._log("walk_settled", "success", "산책 DB 정산을 확인했습니다.", session_id=session_id, duplicate=pet is None)
        if pet is not None:
            self._publish("boodi/event/walk", {"session_id": session_id, "campus_minutes": summary.minutes,
                                             "place_ids": list(places), "hp_gain": gain})
            self._publish("boodi/pet/state", pet.mqtt_state())
        outcome: Outcome = await self._command(write, CommandCode.WALK_ACK, (summary.session_id,))
        if outcome != "success":
            self.close()
        else:
            self._walk_pending = False
            if pet is not None:
                if await self._sync(write, await asyncio.to_thread(self._store.state)):
                    if self._ai is not None and self._ai_extra_events:
                        await self._ai_event(write, "walk_return", session_id,
                                             walk={"session_id": session_id, "campus_minutes": summary.minutes,
                                                   "places": list(places), "hp_gain": gain},
                                             report_extra={"campus_seconds": seconds} if seconds is not None else None,
                                             pre_walk_energy=pet.energy - gain)

    async def run(self, write: Callable[[bytes], Awaitable[None]], ready: Callable[[], None]) -> None:
        pet: Pet = await asyncio.to_thread(self._store.state)
        if not await self._sync(write, pet) or self.closed:
            return
        self.connected = True
        ready()
        if self._ai is not None:
            self.notify_pending()  # 연결 전에 접수된 웹 요청 (오래된 것은 만료 처리)
        while not self.closed:
            item = await self._queue.get()
            if self.closed or item is None:
                break
            try:
                if item == TICK:
                    self._tick_queued = False
                    await self._tick(write)
                elif item == PENDING:
                    if self._pending_flag:
                        await self._drain_pending(write)
                elif isinstance(item, bytes):
                    await self._settle(write, item)
                else:
                    await self._event(write, *item)
                if self._pending_flag and not self.closed and self._queue.empty():
                    await self._drain_pending(write)  # 큐가 가득 차 신호를 못 넣은 경우
            except (ValueError, sqlite3.Error) as error:
                self._log("game_input_rejected", "rejected", "장치 입력 또는 DB 처리를 완료하지 못했습니다.",
                          error_type=type(error).__name__)
