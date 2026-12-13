"""Jetson Compose 서비스 진입점."""

import asyncio
import fcntl
import json
import logging
import math
import os
import signal
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bleak.exc import BleakError
from dbus_fast.errors import DBusError
from simulator.jetson.mqtt_output import MqttOutput

from jetson.ble_transport import BluezTransport
from jetson.runtime_session import GameSession, PendingBell
from jetson.runtime_status import STATUS_FILE, STATUS_INTERVAL, write_runtime_status
from jetson.runtime_store import CommandIds, RuntimeStore
from jetson.satiety import SatietyClock
from jetson.vision_result import VisionClient, VisionResult, VisionUnavailable

KST = timezone(timedelta(hours=9))
LOGGER = logging.getLogger("jetson.runtime")


def log(event: str, outcome: str, message: str = "MQTT 상태를 처리했습니다.", **details: object) -> None:
    if outcome == "queued":
        outcome = "pending"
    level: str = "WARNING" if outcome in {"failure", "rejected"} else "INFO"
    entry: dict[str, object] = {
        "timestamp": datetime.now(KST).isoformat(timespec="milliseconds"),
        "level": level, "component": "jetson", "module": "game_runtime",
        "event": event, "message": message, "outcome": outcome,
        "environment": os.environ.get("APP_ENV", "development"),
    }
    for key in ("cmd_id", "session_id"):
        if key in details:
            entry[key] = details.pop(key)
    if details:
        entry["details"] = details
    LOGGER.log(logging.WARNING if level == "WARNING" else logging.INFO, json.dumps(entry, ensure_ascii=False))


def place_mapping(value: str) -> dict[int, str]:
    items: dict[int, str] = {}
    for item in value.split(",") if value else ():
        code_text, separator, place = item.partition("=")
        if not separator or not code_text.isascii() or not code_text.isdecimal() or not place:
            raise ValueError("방문 코드 설정 형식은 숫자=장소ID입니다.")
        code: int = int(code_text)
        if not 1 <= code <= 255 or code in items or place in items.values():
            raise ValueError("방문 코드·장소는 중복 없이 모두 유효해야 합니다.")
        items[code] = place
    return items


def timeout_setting(name: str) -> float:
    value: float = float(os.environ.get(name, ""))
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name}에는 양수 초 단위 값을 지정하세요.")
    return value


async def run(store: RuntimeStore, ids: CommandIds, transport: BluezTransport, mqtt: MqttOutput,
              places: dict[int, str], ack_timeout: float, vision: VisionClient | None = None,
              ai=None, ai_extra_events: bool = False, env_cooldown: float = 60.0,
              env_max_age: float | None = None, pending_ttl: float = 0.0,
              bell: PendingBell | None = None) -> None:
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    status_path: Path = store.directory / STATUS_FILE
    satiety = SatietyClock()  # 재연결 때 같은 캐릭터의 초 단위 잔여 시간과 알림 상태를 이어 쓴다.
    status: dict[str, bool] = {"online": True, "arduino_connected": False, "walking": False}

    async def status_loop(session: GameSession) -> None:
        while True:
            session.update_status()
            session.notify_tick()
            if ai is not None and session.connected:
                session.notify_pending()  # 접수 알림이 유실돼도 주기적으로 DB의 pending을 확인
            await asyncio.sleep(STATUS_INTERVAL)

    async def detect() -> VisionResult | None:
        if vision is None:
            return None
        try:
            return await asyncio.wait_for(asyncio.to_thread(vision.detect), vision.timeout)
        except asyncio.TimeoutError as error:
            raise VisionUnavailable("음식 인식 제한 시간이 지났습니다.") from error

    try:
        while not stop.is_set():
            session = GameSession(store, ids, places, ack_timeout, mqtt.publish, log, detect if vision else None,
                                  ai, ai_extra_events, env_cooldown, env_max_age, pending_ttl, satiety=satiety)
            if bell is not None:
                bell.attach(loop, session)  # 웹 접수 스레드 → 현재 BLE 세션 알림

            def ready() -> None:
                status["arduino_connected"] = True
                mqtt.publish("boodi/system/status", status.copy())
                session.update_status()
                log("ble_connected", "success", "Arduino 상태 동기화를 완료했습니다.")

            connection = asyncio.create_task(transport.run(session, ready))
            stopped = asyncio.create_task(stop.wait())
            heartbeat = asyncio.create_task(status_loop(session))
            try:
                done, _ = await asyncio.wait((connection, stopped, heartbeat), return_when=asyncio.FIRST_COMPLETED)
                if heartbeat in done:
                    heartbeat.result()
                if connection in done:
                    connection.result()
            except PermissionError as error:
                log("ble_peer_rejected", "rejected", "Arduino 연결 또는 런타임 권한 검증에 실패했습니다.",
                    error_type=type(error).__name__)
            except (BleakError, DBusError, OSError, asyncio.TimeoutError, sqlite3.Error, ValueError) as error:
                log("runtime_connection", "failure", "연결 또는 상태 조회를 완료하지 못했습니다.",
                    stage=transport.stage, error_type=type(error).__name__)
            finally:
                if bell is not None:
                    bell.detach(session)
                session.close()
                if not connection.done():
                    if status["arduino_connected"]:
                        await asyncio.gather(connection, return_exceptions=True)
                    else:
                        connection.cancel()
                for task in (stopped, heartbeat):
                    task.cancel()
                await asyncio.gather(connection, stopped, heartbeat, return_exceptions=True)
                status["arduino_connected"] = False
                mqtt.publish("boodi/system/status", status.copy())
                write_runtime_status(status_path, True, False, None)
            try:
                await asyncio.wait_for(stop.wait(), timeout=2)
            except asyncio.TimeoutError:
                pass
    finally:
        write_runtime_status(status_path, False, False, None)


def start_command_intake(database: Path, bell: PendingBell):
    """웹 명령 접수 서버(command_processor)를 별도 스레드로 띄운다. 실패하면 Web은 503을 받고 게임은 계속한다."""
    from jetson.command_processor import CommandProcessor, make_server
    host = os.environ.get("JETSON_COMMAND_HOST", "command-intake")
    port = int(os.environ.get("JETSON_COMMAND_PORT", "8100"))
    try:
        server = make_server(CommandProcessor(database, bell.ring, camera_session=bell.camera_session,
                                               walk_target=bell.walk_target),
                             host=host, port=port,
                             food_photo=bell.food_photo)
    except OSError as error:
        log("command_intake", "failure", "웹 명령 접수 서버를 시작하지 못했습니다.", host=host, port=port,
            error_type=type(error).__name__)
        return None
    threading.Thread(target=server.serve_forever, name="command-intake", daemon=True).start()
    log("command_intake", "success", "웹 명령 접수 서버를 시작했습니다.", host=host, port=port)
    return server


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        if os.environ.get("APP_ENV") not in {"development", "test", "production"}:
            raise ValueError("APP_ENV 값은 development, test, production 중 하나여야 합니다.")
        database = Path("/app/data/sqlite/boodi.db")
        store = RuntimeStore(database)
        transport = BluezTransport(os.environ["JETSON_BLE_ADDRESS"].upper(),
                                   os.environ.get("JETSON_BLE_ADAPTER", "hci0"),
                                   timeout_setting("JETSON_BLE_CONNECT_SECONDS"),
                                   os.environ.get("JETSON_BLE_MODE", "secure"))
        ack_timeout: float = timeout_setting("JETSON_BLE_ACK_SECONDS")
        vision: VisionClient | None = None
        if os.environ.get("JETSON_VISION_BUDGET_SECONDS"):
            vision = VisionClient(timeout_setting("JETSON_VISION_BUDGET_SECONDS") + 1,
                                  os.environ.get("JETSON_VISION_HOST", "vision"),
                                  int(os.environ.get("JETSON_VISION_PORT", "8080")))
        ai = None
        ai_extra_events = os.environ.get("JETSON_AI_EXTRA_EVENTS", "0") == "1"
        env_cooldown = 60.0
        env_max_age: float | None = None
        pending_ttl = 0.0
        bell = PendingBell()  # command_processor의 notify(event_id) → 현재 BLE 세션에 알림
        if os.environ.get("JETSON_AI_ENABLED", "0") == "1":
            if vision is None:
                raise ValueError("AI 모드에는 JETSON_VISION_BUDGET_SECONDS 설정이 필요합니다.")
            from jetson.ai_bridge import AIEventBridge
            from llm.runtime import LLMRuntime
            guard_mode = os.environ.get("JETSON_GUARD_MODE", "validate")
            report = os.environ.get("JETSON_AI_REPORT", "0") == "1"  # 실행 후 도구 결과로 2차 보고
            runtime = LLMRuntime(version=os.environ.get("JETSON_LLM_VERSION") or None,
                                 model_id=os.environ.get("JETSON_LLM_MODEL_ID") or None,
                                 url=os.environ.get("JETSON_LLM_URL", "http://host.docker.internal:8081"),
                                 timeout=timeout_setting("JETSON_LLM_TIMEOUT_SECONDS"), guard_mode=guard_mode,
                                 report_timeout=float(os.environ.get("JETSON_LLM_REPORT_TIMEOUT_SECONDS") or 8))
            ai = AIEventBridge(database, runtime,
                               allow_degraded=os.environ.get("JETSON_AI_ALLOW_DEGRADED", "0") == "1", report=report)
            if ai_extra_events:
                env_cooldown = timeout_setting("JETSON_AI_ENV_COOLDOWN_SECONDS")
            if os.environ.get("JETSON_ENV_MAX_AGE_SECONDS", "15") != "0":
                env_max_age = float(os.environ.get("JETSON_ENV_MAX_AGE_SECONDS") or 15)
            pending_ttl = float(os.environ.get("JETSON_PENDING_TTL_SECONDS") or 0)  # 0: 만료 안 함(명세 기본)
            ai_settings = dict(model=runtime.version, extra_events=ai_extra_events, allow_degraded=ai.allow_degraded,
                               guard_mode=guard_mode, report=report, env_max_age=env_max_age, pending_ttl=pending_ttl)
        places: dict[int, str] = place_mapping(os.environ.get("JETSON_PLACE_CODES", ""))
        broker: str = os.environ["JETSON_MQTT_HOST"]
        if not broker:
            raise ValueError("MQTT 브로커 주소를 지정하세요.")
        with (store.directory / "game-runtime.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if ai is not None:
                # 단일 실행 잠금을 얻은 런타임만 중단된 processing 요청을 정리한다.
                # 잠금 전에 복구하면 중복 실행된 런타임이 기존 런타임의 처리 중 요청을 바꿀 수 있다.
                recovered = ai.recover_interrupted()
                log("ai_enabled", "success", "AI 런타임 활성화", recovered_processing=recovered, **ai_settings)
            ids = CommandIds(store.directory / "ble-command-id")
            mqtt = MqttOutput(Path("/run/secrets/jetson_mqtt_password"), store.state().mqtt_state(), log,
                              host=broker, client_prefix="boodi-jetson",
                              system={"online": True, "arduino_connected": False})
            intake = start_command_intake(database, bell) if ai is not None else None
            try:
                asyncio.run(run(store, ids, transport, mqtt, places, ack_timeout, vision, ai, ai_extra_events, env_cooldown,
                                env_max_age, pending_ttl, bell))
            finally:
                if intake is not None:
                    intake.shutdown()
                    intake.server_close()
                mqtt.close()
    except (KeyError, OSError, OverflowError, ValueError, sqlite3.Error) as error:
        log("runtime_start_or_run", "failure", "Jetson 런타임 실행을 중단했습니다.", error_type=type(error).__name__)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
