from __future__ import annotations

import json
import logging
import os
from collections import deque
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from math import isfinite
from typing import Final, TYPE_CHECKING
from uuid import uuid4

from arduino.device import AckMode, GpsFix, VirtualArduino, WalkMode
from ble_codec import (
    COMMAND_LIMITS,
    CommandCode,
    EventCode,
    MenuId,
    parse_command,
    parse_event,
    parse_walk,
    validate_args,
)
from jetson.game import FeedDecision, GameUnavailable, PetState, PetSwitchBlocked, SimulatorGame
if TYPE_CHECKING:
    from jetson.mqtt_output import MqttOutput
from jetson.peer import VirtualJetson

KST: Final[timezone] = timezone(timedelta(hours=9))
FOODS: Final[frozenset[str]] = frozenset({"banana", "apple", "orange", "broccoli", "carrot"})
VISION_CONFIRMATION_MINIMUM = 0.8
LOGGER = logging.getLogger("boodi.simulator")
LOGGER.setLevel(logging.INFO)
LOGGER.propagate = False
if not LOGGER.handlers:
    LOGGER.addHandler(logging.StreamHandler())


def integer(value: object) -> int:
    if type(value) is not int:
        raise ValueError("정수 값을 입력하세요.")
    return value


def number(value: object) -> float:
    if type(value) is not float and type(value) is not int:
        raise ValueError("유한한 수를 입력하세요.")
    try:
        converted = float(value)
    except OverflowError:
        raise ValueError("유한한 수를 입력하세요.") from None
    if not isfinite(converted):
        raise ValueError("유한한 수를 입력하세요.")
    return converted


def scale_tenths(value: object) -> int:
    number(value)
    scaled = Decimal(str(value)) * 10
    if scaled != scaled.to_integral_value():
        raise ValueError("센서값은 소수 첫째 자리까지 입력하세요.")
    return int(scaled)


def log_event(event: str, outcome: str, **details: object) -> None:
    LOGGER.info(json.dumps({
        "timestamp": datetime.now(KST).isoformat(timespec="milliseconds"),
        "level": "INFO", "component": "simulator", "module": "device_control",
        "event": event, "message": "가상 장치 조작 처리", "environment": os.environ.get("APP_ENV", "development"),
        "outcome": outcome, "details": details,
    }, ensure_ascii=False))


class ControlPanel:
    def __init__(self, arduino: VirtualArduino, jetson: VirtualJetson,
                 game: SimulatorGame | None = None, mqtt: MqttOutput | None = None, *, ai_bridge=None,
                 yolo_input: Callable[[], dict[str, object]] | None = None) -> None:
        self.arduino = arduino
        self.jetson = jetson
        self.game = game
        self.mqtt = mqtt
        self.ai_bridge = ai_bridge
        self._yolo_input = yolo_input
        self._ai_last_cmd_id = None
        self._instance_id = uuid4().hex
        self.pet = game.state() if game else None
        self.pet_options = game.available_pets() if game else []
        self.events: deque[dict[str, object]] = deque(maxlen=64)
        self.vision: dict[str, object] | None = None
        self.environment: tuple[float, float] | None = None
        self._feed_command: tuple[int, FeedDecision] | None = None

    def snapshot(self) -> dict[str, object]:
        device = self.arduino
        summary = self.jetson.last_summary
        walk = None if device.walk_id is None else f"{device.walk_id:016x}"
        return {
            "game_enabled": self.game is not None,
            "pet_state": self.pet.mqtt_payload() if self.pet else None,
            "pet_options": self.pet_options,
            "connected": device.connected,
            "ack_mode": device.ack_mode.value,
            "walk_id": walk,
            "walk_mode": device.walk_mode.value if device.walk_mode else None,
            "walk_waiting": bool(device.walk_packets),
            "gps": None if device.gps_fix is None else {
                "fix": device.gps_fix.value,
                "seconds": device.gps_seconds,
                "places": sorted(device.gps_places),
            },
            "place_codes": sorted(device.place_codes),
            "last_summary": None if summary is None else {
                **asdict(summary), "session_id": f"{summary.session_id:016x}",
            },
            "last_action": device.last_action,
            "state_args": device.state_args,
            "status_view_open": device.status_view_open,
            "action_runs": device.action_runs,
            "can_resend_command": self.jetson.last_command is not None and self.jetson.last_command.cmd_id != self._ai_last_cmd_id,
            "vision_mode": "yolo" if self._yolo_input else "manual",
            "vision": self.vision,
            "events": list(self.events),
        }

    def dispatch(self, name: str, data: dict[str, object]) -> dict[str, object]:
        match name:
            case "connection":
                connected = data.get("connected")
                if type(connected) is not bool:
                    raise ValueError("연결 상태는 참 또는 거짓이어야 합니다.")
                pet = self.game.state() if self.game and connected else None
                self.arduino.connected = connected
                if not connected:
                    self.jetson.disconnect()
                    self.environment = None
                    if self._yolo_input:
                        self.vision = None
                self._record("connection", "local", "success", connected=connected)
                self._publish_system()
                if pet:
                    self.pet = pet
                    self._sync_pet(pet)
            case "ack-mode":
                try:
                    self.arduino.ack_mode = AckMode(data.get("mode"))
                except ValueError:
                    raise ValueError("성공, 실패, 유실 중 하나를 선택하세요.") from None
                self._record("ack_mode", "local", "success", mode=self.arduino.ack_mode.value)
            case "env":
                self._event(self.arduino.notify(EventCode.ENV, (
                    scale_tenths(data.get("temperature")), scale_tenths(data.get("humidity")),
                )))
            case "shake":
                self._event(self.arduino.notify(EventCode.SHAKE, ()))
                if self.game:
                    pet = self.game.apply_shake()
                    if not pet.sleeping:
                        self._publish_pet(pet)
                        self._sync_pet(pet)
                        self._command(self.jetson.command(CommandCode.ACTION, (6, 0, 0)))
            case "menu":
                self._select_menu(data)
            case "close-device-status":
                self.arduino.status_view_open = False
            case "start-walk":
                try:
                    mode = WalkMode(data.get("mode", WalkMode.MANUAL.value))
                except ValueError:
                    raise ValueError("분 단위 또는 GPS 산책 방식을 선택하세요.") from None
                self._start_walk(mode)
            case "gps":
                try:
                    fix = GpsFix(data.get("fix"))
                except ValueError:
                    raise ValueError("교내, 교외 또는 수신 실패를 선택하세요.") from None
                place = data.get("place")
                self.arduino.record_gps(
                    fix, integer(data.get("seconds")), None if place is None else integer(place),
                )
                self._record("gps_sample", "local", "success", fix=fix.value)
            case "finish-walk":
                if self.arduino.walk_mode == WalkMode.GPS:
                    if self.arduino.gps_fix is None:
                        raise ValueError("GPS 샘플을 한 번 이상 입력하세요.")
                    minutes = self.arduino.gps_seconds // 60
                    place_codes = tuple(sorted(self.arduino.gps_places))
                else:
                    places = data.get("places")
                    if not isinstance(places, list):
                        raise ValueError("방문 코드 목록을 입력하세요.")
                    minutes = integer(data.get("minutes"))
                    place_codes = tuple(map(integer, places))
                self._finish_walk(minutes, place_codes)
            case "resend-walk":
                self._walk(self.arduino.resend_walk())
            case "select-pet":
                if self.game is None:
                    raise ValueError("캐릭터 변경은 게임 실행 모드에서만 사용할 수 있습니다.")
                if self.arduino.walk_id is not None:
                    raise PetSwitchBlocked("산책을 끝내고 정산한 뒤 캐릭터를 바꿀 수 있습니다.")
                pet = self.game.select_pet(integer(data.get("pet_id")))
                self._record("pet_selected", "local", "success", pet_id=pet.pet_id)
                self._publish_pet(pet)
                if self.arduino.connected:
                    self._sync_pet(pet)
            case "set-pet-state":
                if self.game is None:
                    raise ValueError("펫 상태 설정은 게임 실행 모드에서만 사용할 수 있습니다.")
                sleeping = integer(data.get("sleeping"))
                if sleeping == 1 and self.arduino.walk_id is not None:
                    raise ValueError("산책을 정산한 뒤 재울 수 있습니다.")
                pet = self.game.set_test_state(
                    integer(data.get("satiety")), integer(data.get("happiness")),
                    integer(data.get("energy")), sleeping,
                )
                if pet.sleeping:
                    self.arduino.status_view_open = False
                self._record("pet_state_saved", "local", "success", pet_id=pet.pet_id)
                self._publish_pet(pet)
                if self.arduino.connected:
                    self._sync_pet(pet)
            case "command":
                self.arduino.require_connection()
                code = data.get("code")
                if code == "action":
                    args = tuple(
                        integer(data.get(key)) for key in ("animation_id", "led_id", "sound_id")
                    )
                    if self.game and args[0] == 3:
                        validate_args(args, COMMAND_LIMITS[CommandCode.ACTION])
                        self._feed(self.game)
                    else:
                        self._command(self.jetson.command(CommandCode.ACTION, args))
                elif code == "state":
                    if self.game is not None:
                        raise ValueError("게임 실행 모드에서는 펫 상태 설정으로 값을 저장하세요.")
                    self._command(self.jetson.command(CommandCode.STATE, tuple(
                        integer(data.get(key))
                        for key in ("character_id", "satiety", "happiness", "energy", "sleeping")
                    )))
                elif code == "walk_ack" and self.game is None and self.jetson.last_summary is not None:
                    self._command(self.jetson.command(
                        CommandCode.WALK_ACK, (self.jetson.last_summary.session_id,)
                    ))
                else:
                    raise ValueError("명령 또는 전체 수신한 산책을 확인하세요.")
            case "resend-command":
                self.arduino.require_connection()
                if self.jetson.last_command and self.jetson.last_command.cmd_id == self._ai_last_cmd_id:
                    raise ValueError("AI 이벤트 명령은 자동 재실행하지 않습니다. ACK 미확인 기록을 확인하세요.")
                self._command(self.jetson.resend_command())
            case "vision":
                self._set_vision(data)
            case "clear-events":
                self.events.clear()
            case _:
                raise ValueError("알 수 없는 제어판 조작입니다.")
        return self.snapshot()

    def _is_sleeping(self) -> bool:
        if self.game:
            return self.game.state().sleeping == 1
        return self.arduino.state_args is not None and self.arduino.state_args[-1] == 1

    def _select_menu(self, data: dict[str, object]) -> None:
        try:
            menu = MenuId(integer(data.get("menu_id")))
        except ValueError:
            raise ValueError("지원되는 메뉴를 선택하세요.") from None
        is_sleeping = self._is_sleeping()
        if is_sleeping and menu != MenuId.WAKE and not (self.ai_bridge and menu == MenuId.FEED):
            raise ValueError("수면 중에는 깨우기만 선택할 수 있습니다.")
        if not is_sleeping and menu == MenuId.WAKE:
            raise ValueError("이미 깨어 있습니다.")
        test_minutes = data.get("sleep_minutes")
        if test_minutes is not None and (menu != MenuId.WAKE or self.game is None):
            raise ValueError("테스트 수면 시간은 게임 실행 모드에서 깨울 때 입력하세요.")
        if menu in (MenuId.SLEEP, MenuId.WAKE):
            if menu == MenuId.SLEEP and self.arduino.walk_id is not None:
                raise ValueError("산책을 정산한 뒤 재울 수 있습니다.")
            self._event(self.arduino.notify(EventCode.MENU_SELECT, (menu.value,)))
            if self.game:
                pet, gain = self.game.change_sleep(
                    menu == MenuId.SLEEP, None if test_minutes is None else integer(test_minutes),
                )
                self.arduino.status_view_open = False
                self._record("sleep_changed", "local", "success", sleeping=pet.sleeping, happiness_gain=gain)
                self._publish_pet(pet)
                self._sync_pet(pet)
            return

        start_menu_walk = menu == MenuId.WALK and data.get("walk_phase") == "start"
        minutes = None
        if menu == MenuId.WALK and "minutes" in data:
            minutes = integer(data["minutes"])
            if not 0 <= minutes <= 65535:
                raise ValueError("산책 시간은 0~65535분으로 입력하세요.")
        if start_menu_walk or minutes is not None:
            self._start_walk(WalkMode.MANUAL)
        if self.arduino.connected or (menu != MenuId.STATUS and minutes is None and not start_menu_walk):
            self._event(self.arduino.notify(EventCode.MENU_SELECT, (menu.value,)))
        self.arduino.status_view_open = menu == MenuId.STATUS
        if menu == MenuId.FEED and self.game:
            self._feed(self.game)
        if minutes is not None:
            self._finish_walk(minutes, ())

    def _set_vision(self, data: dict[str, object]) -> None:
        if self._yolo_input:
            raise ValueError("YOLO 모드에서는 밥 주기를 실행해 음식을 인식하세요.")
        food = data.get("food")
        if food is None:
            self.vision = None
        elif isinstance(food, str) and food in FOODS:
            percent = number(data.get("confidence_percent"))
            latency = integer(data.get("latency_ms"))
            if not 0 <= percent <= 100 or not 0 <= latency <= 2**32 - 1:
                raise ValueError("신뢰도 또는 추론 시간이 범위를 벗어났습니다.")
            self.vision = {"food": food, "conf": percent / 100, "latency_ms": latency}
        else:
            raise ValueError("지원되는 음식 코드 또는 미검출을 선택하세요.")
        self._record("vision_configured", "local", "success", detected=self.vision is not None)
        if self.mqtt and self.vision is not None:
            self.mqtt.publish("boodi/ai/vision", self.vision)

    def _recognize_food(self) -> None:
        if not self._yolo_input:
            return
        self.vision = None
        try:
            result = self._yolo_input()
        except GameUnavailable:
            self._record("vision_unavailable", "local", "failure")
            raise
        self.vision = result
        single = result["food"] in FOODS
        self._record("vision_detected", "local", "success", detected=single)
        if self.mqtt and single:
            self.mqtt.publish("boodi/ai/vision", {k: result[k] for k in ("food", "conf", "latency_ms")})

    def _feed(self, game: SimulatorGame) -> None:
        self._recognize_food()
        if self.ai_bridge is not None:
            # 기존 가상 먹이 판단을 중복 적용하지 않음. 같은 이벤트 내 인식값만 사용.
            self._feed_command = None
            rec = self.ai_bridge.run_event(
                uuid4().hex, "food_seen", self._send_ai_binary,
                environment=self.environment, vision=self.vision,
                walking=self.arduino.walk_id is not None,
                publish=self.mqtt.publish if self.mqtt else None,
            )
            self.pet = game.state()
            self._record("ai_feed", "local", rec["db_status"],
                         event_id=rec["event_id"], validation_status=rec.get("validation_status"),
                         expected_rule=rec.get("expected_rule"), state_sync_status=rec.get("state_sync_status"))
            return
        food = None
        if (self.vision and self.vision["food"] in FOODS
                and number(self.vision["conf"]) >= VISION_CONFIRMATION_MINIMUM):
            food = str(self.vision["food"])
        decision = game.decide_feed(food, self.environment)
        args = (3, 1, 1) if decision.reason is None else (5, 2, 2)
        packet = self.jetson.command(CommandCode.ACTION, args)
        self._feed_command = parse_command(packet).cmd_id, decision
        self._command(packet)

    def _send_ai_binary(self, code, args) -> dict:
        """AI 전용 가상 전송. 기존 _command의 먹이 정산/대사 기록을 다시 실행하지 않는다."""
        self.arduino.require_connection()
        packet = self.jetson.command(CommandCode(int(code)), tuple(args))
        command = parse_command(packet)
        self._ai_last_cmd_id = command.cmd_id
        self._record(command.code.name.lower(), "jetson → arduino", "success", packet=packet, cmd_id=command.cmd_id)
        # 연결이 유지되는 가상 장치에서만 같은 바이트로 한 번 재시도한다.
        for _ in range(2):
            execution = self.arduino.receive(packet)
            if execution.packet is None:
                continue
            self._event(execution.packet, duplicate=execution.duplicate)
            _, event, values = parse_event(execution.packet)
            if event == EventCode.EXEC_ACK and values[0] == command.cmd_id:
                return {"status": "success" if values[1] == 0 else "failed", "cmd_id": command.cmd_id}
        self._record("exec_ack_missing", "arduino → jetson", "pending", cmd_id=command.cmd_id)
        return {"status": "unknown", "cmd_id": command.cmd_id}

    def _command(self, data: bytes) -> None:
        command = parse_command(data)
        self._record(command.code.name.lower(), "jetson → arduino", "success",
                     packet=data, cmd_id=command.cmd_id)
        execution = self.arduino.receive(data)
        if execution.packet is None:
            self._record("exec_ack_missing", "arduino → jetson", "pending",
                         cmd_id=command.cmd_id, duplicate=execution.duplicate)
        else:
            self._event(execution.packet, duplicate=execution.duplicate)
        if self.game and command.code == CommandCode.ACTION:
            status = "unknown" if execution.packet is None else ("failed" if execution.result else "success")
            event_id = f"{self._instance_id}-{command.cmd_id:08x}"
            if self._feed_command and self._feed_command[0] == command.cmd_id:
                decision = self._feed_command[1]
                text, pet = self.game.record_feed(event_id, command.cmd_id, decision, status, command.args[0])
                if status == "unknown":
                    outcome, message = "warning", "먹이기 실행 ACK를 확인하지 못했습니다. 마지막 명령을 재전송해 주세요."
                elif status == "failed":
                    outcome, message = "error", "먹이기 명령 실행에 실패했습니다."
                elif decision.reason:
                    outcome, message = "warning", decision.reason
                else:
                    outcome, message = "success", "밥을 먹었어요."
                    if pet and self.pet and self.pet.pet_id == pet.pet_id:
                        self._publish_pet(pet)
                        self._sync_pet(pet)
                self._record("feed_result", "local", outcome, message=message, cmd_id=command.cmd_id)
            else:
                text = self.game.record_action(event_id, command.cmd_id, command.args, status)
            if text is not None and self.mqtt:
                self.mqtt.publish("boodi/chat/out", {"event_id": event_id, "text": text})

    def _sync_pet(self, pet: PetState) -> None:
        args = pet.device_args()
        if args is None:
            self._record("state_sync", "local", "failure", reason="unknown_character")
            return
        self._command(self.jetson.command(CommandCode.STATE, args))

    def _publish_pet(self, pet: PetState) -> None:
        self.pet = pet
        if self.mqtt:
            self.mqtt.publish("boodi/pet/state", pet.mqtt_payload())

    def _publish_system(self) -> None:
        if self.mqtt:
            self.mqtt.publish("boodi/system/status", {
                "online": True,
                "arduino_connected": self.arduino.connected,
                "walking": self.arduino.walk_id is not None and not self.arduino.walk_packets,
            })

    def _event(self, data: bytes, *, duplicate: bool = False) -> None:
        sequence, code, args = parse_event(data)
        details = {"seq": sequence}
        if code == EventCode.EXEC_ACK:
            details.update(cmd_id=args[0], duplicate=duplicate)
        outcome = "failure" if code == EventCode.EXEC_ACK and args[1] else "success"
        self._record(code.name.lower(), "arduino → jetson", outcome, packet=data, **details)
        if code == EventCode.ENV:
            temp, humidity = args[0] / 10, args[1] / 10
            self.environment = (temp, humidity)
            if self.mqtt:
                self.mqtt.publish("boodi/sensor/env", {"temp": temp, "humidity": humidity})

    def _start_walk(self, mode: WalkMode) -> None:
        if self._is_sleeping():
            raise ValueError("캐릭터가 깨어난 뒤 산책을 시작할 수 있습니다.")
        session_id = self.arduino.start_walk(mode)
        self._record("walk_start", "local", "success", session_id=f"{session_id:016x}", mode=mode.value)
        self._publish_system()

    def _finish_walk(self, minutes: int, places: tuple[int, ...]) -> None:
        packets = self.arduino.finish_walk(minutes, places)
        self._publish_system()
        if packets:
            self._walk(packets)
        else:
            self._record("walk_held", "local", "pending")

    def _walk(self, packets: tuple[bytes, ...]) -> None:
        for data in packets:
            part = parse_walk(data)
            previous = self.jetson.last_summary
            summary = self.jetson.receive_walk(data)
            self._record("walk_fragment", "arduino → jetson", "success", packet=data,
                         session_id=f"{part.session_id:016x}", fragment_index=part.index)
            if summary is not None:
                self._record("walk_received", "local", "success",
                             session_id=f"{summary.session_id:016x}", duplicate=previous == summary)
                if self.game:
                    pet, walk, duplicate = self.game.settle_walk(summary)
                    self._record("walk_settled", "local", "success",
                                 session_id=walk["session_id"], duplicate=duplicate)
                    if self.mqtt and not duplicate:
                        self.mqtt.publish("boodi/event/walk", walk)
                    self._publish_pet(pet)
                    self._sync_pet(pet)
                    self._command(self.jetson.command(CommandCode.WALK_ACK, (summary.session_id,)))

    def _record(self, event: str, direction: str, outcome: str, *,
                packet: bytes | None = None, **details: object) -> None:
        timestamp = datetime.now(KST).isoformat(timespec="milliseconds")
        self.events.appendleft({
            "timestamp": timestamp, "event": event, "direction": direction, "outcome": outcome,
            "packet": packet.hex(" ") if packet is not None else None, **details,
        })
        log_event(event, outcome, direction=direction, **details)
