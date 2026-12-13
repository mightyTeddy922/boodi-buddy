"""한 BLE 연결에서 순서대로 게임 이벤트를 처리한다."""

import asyncio
import sqlite3
from time import monotonic, monotonic_ns
from uuid import uuid4
from collections.abc import Awaitable, Callable, Mapping
from typing import Literal

from simulator.ble_codec import (
    CHARACTER_MENU, Command, CommandCode, EventCode, MenuId, WalkAssembler, WalkSummary, encode_command, parse_event,
)

from jetson.runtime_store import CommandIds, Pet, RuntimeStore
from jetson.runtime_status import STATUS_FILE, write_runtime_status
from jetson.vision_result import VisionResult, VisionUnavailable

Payload = Mapping[str, int | str | bool | float | list[str]]
Publish = Callable[[str, Payload], None]
Log = Callable[..., None]
Outcome = Literal["success", "failed", "unknown"]


class GameSession:
    def __init__(self, store: RuntimeStore, ids: CommandIds, places: dict[int, str],
                 ack_timeout: float, publish: Publish, log: Log,
                 detect: Callable[[], Awaitable[VisionResult | None]] | None = None,
                 ai=None, ai_extra_events: bool = False, env_cooldown: float = 60.0) -> None:
        self._store: RuntimeStore = store
        self._ids: CommandIds = ids
        self._places: dict[int, str] = places
        self._walk: WalkAssembler = WalkAssembler(frozenset(places))
        self._timeout: float = ack_timeout
        self._publish: Publish = publish
        self._log: Log = log
        self._detect: Callable[[], Awaitable[VisionResult | None]] | None = detect
        self._queue: asyncio.Queue[tuple[EventCode, tuple[int, ...], int] | bytes | None] = asyncio.Queue(64)
        self._sequence: int | None = None
        self._waiting: tuple[int, asyncio.Future[int | None]] | None = None
        self._walk_pending = False
        self.walking = False
        self._pet_id: int | None = None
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
        self.vision: VisionResult | None = None

    def update_status(self) -> None:
        write_runtime_status(self._store.directory / STATUS_FILE, True, self.connected and not self.closed,
                             self.environment, self.vision, walking=self.walking, action=self._display)

    def _display_changed(self) -> None:
        # 상태 파일 오류가 BLE 완료 응답이나 보상 처리를 가로막지 않게 한다.
        try:
            self.update_status()
        except OSError as error:
            self._log("display_status_error", "failure", "화면 상태 저장 실패", error_type=type(error).__name__)

    def _set_walking(self, active: bool) -> None:
        if self.walking != active:
            self.walking = active
            self._display_changed()
            self._publish("boodi/system/status", {"online": True, "arduino_connected": self.connected,
                                                   "walking": active})

    def close(self) -> None:
        self.closed = True
        self.connected = False
        self.walking = False
        self._display = None
        self.environment = None
        self.vision = None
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
        else:
            self._pet_id = pet.pet_id
        return outcome == "success"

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
        """동기 AI/SQLite를 워커에서, BLE Write·ACK는 원래 이벤트 루프에서 처리한다.

        run()은 완료까지 다음 게임 이벤트를 꺼내지 않는다. EXEC_ACK는 receive_event에서
        즉시 처리하므로 교착하지 않는다. 종료 시에도 워커가 끝날 때까지 새 세션을 시작하지 않는다.
        """
        if self.closed or self._ai is None:
            return
        loop = asyncio.get_running_loop()
        event_id = f"nano-{self._session_id}-{event}-{sequence}-{uuid4().hex}"

        async def command(code, args):
            if self.closed:
                return {"status": "unknown", "cmd_id": None}
            command_id = await asyncio.to_thread(self._ids.next)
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
            self._ai.run_event, event_id, event, send,
            environment=self.environment, walking=self._walk_pending,
            publish=publish, is_active=lambda: not self.closed, **data))
        try:
            rec = await asyncio.shield(worker)
        except asyncio.CancelledError:
            self.close()
            await asyncio.gather(worker, return_exceptions=True)
            raise
        self._log("ai_event", "success" if rec.get("db_status") == "success" else "failure",
                  "AI 이벤트 처리 결과", event_id=rec.get("event_id"),
                  validation_status=rec.get("validation_status"), execution_status=rec.get("db_status"),
                  expected_rule=rec.get("expected_rule"), latency_ms=rec.get("latency_ms"))

    async def _feed(self, write: Callable[[bytes], Awaitable[None]], pet: Pet, sequence: int) -> None:
        self.vision = None
        result: VisionResult | None = None
        input_error = None
        if self._detect is not None:
            try:
                result = await self._detect()
            except VisionUnavailable:
                input_error = "vision_unavailable"
                self._log("vision_unavailable", "failure", "음식 인식 서비스에서 응답을 받지 못했습니다.")
        if self.closed:
            return
        # 기존 웹/상태 파일은 확정된 단일 음식만 표시한다. Guard에는 multiple/person도 전달한다.
        self.vision = result if result is not None and result.confirmed else None
        if self.vision is not None:
            self._publish("boodi/ai/vision", self.vision.payload())
        if self._ai is not None:
            if self._detect is None:
                input_error = "vision_not_configured"
            await self._ai_event(write, "food_seen", sequence,
                                 vision=result.detection_payload() if result else None, input_error=input_error)
        else:
            await self._action(write, pet, sequence, "feed", (5, 2, 2), self.vision)

    async def _event(self, write: Callable[[bytes], Awaitable[None]], code: EventCode,
                     args: tuple[int, ...], sequence: int) -> None:
        if code in (EventCode.MENU_SELECT, EventCode.SHAKE):
            self._log("ble_input", "success", "게임기 입력을 수신했습니다.", seq=sequence,
                      source=MenuId(args[0]).name if code == EventCode.MENU_SELECT else "SHAKE")
        if code == EventCode.ENV:
            environment: dict[str, float] = {"temp": args[0] / 10, "humidity": args[1] / 10}
            self.environment = environment
            self._publish("boodi/sensor/env", environment)
            if self._ai is not None and self._ai_extra_events and not self._walk_pending:
                from llm import thresholds as T
                signature = (environment["temp"] >= T.HOT_TEMP, environment["humidity"] >= T.HUMID,
                             environment["temp"] <= T.COLD_TEMP)
                if self._env_signature is None:
                    self._env_signature = signature  # 초기 센서 수신은 환경 변화가 아니다.
                elif signature != self._env_signature and monotonic() - self._env_last_ai >= self._env_cooldown:
                    self._env_signature = signature
                    self._env_last_ai = monotonic()
                    await self._ai_event(write, "env_change", sequence)
        elif code == EventCode.SHAKE:
            pet: Pet | None = await asyncio.to_thread(self._store.shake)
            if self._ai is not None and self._ai_extra_events and not self._walk_pending:
                # 기존 흔들기 보상(+5, 깨어 있을 때만)은 엔진이 소유한다.
                if pet is not None:
                    self._publish("boodi/pet/state", pet.mqtt_state())
                    if not await self._sync(write, pet):
                        return
                await self._ai_event(write, "shake", sequence)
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
                                             pre_walk_energy=pet.energy - gain)

    async def run(self, write: Callable[[bytes], Awaitable[None]], ready: Callable[[], None]) -> None:
        pet: Pet = await asyncio.to_thread(self._store.state)
        if not await self._sync(write, pet) or self.closed:
            return
        self.connected = True
        ready()
        while not self.closed:
            item = await self._queue.get()
            if self.closed or item is None:
                break
            try:
                if isinstance(item, bytes):
                    await self._settle(write, item)
                else:
                    await self._event(write, *item)
            except (ValueError, sqlite3.Error) as error:
                self._log("game_input_rejected", "rejected", "장치 입력 또는 DB 처리를 완료하지 못했습니다.",
                          error_type=type(error).__name__)
