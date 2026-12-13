"""LLM v3 입력/Guard 결과와 팀 저장소 SQLite·바이너리 BLE 간 어댑터.

기본 게임 엔진은 변경하지 않는다. 단일 이벤트 큐/단일 DB 작성자에서 호출한다.
실물 전송 구현은 별도이며 transport는 명령별 cmd_id 확인 결과를 반환해야 한다.
"""
import json
import math
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from threading import RLock
from uuid import uuid4

from llm.runtime import LLMRuntime, execute
from simulator.ble_codec import CommandCode

CHARACTERS = {"sangsang_bugi": "boogi", "boogi": "boogi", "nyangi": "nyangi", "sangjji": "sangjji"}
CHARACTER_IDS = {"boogi": 1, "nyangi": 2, "sangjji": 3}
EVENT_TYPES = {"food_seen": "feed", "user_command": "user_command", "env_change": "env_change",
               "shake": "shake", "tick": "tick", "walk_return": "walk_return"}
ANIMATION = {"idle": 0, "happy": 1, "hungry": 2, "refuse": 5, "play": 6}
LED_COLORS = ("off", "green", "red", "blue", "yellow", "cyan", "purple", "white")
LED_PATTERNS = ("on", "slow", "fast")
SOUNDS = {"none": 0, "warn": 2, "happy": 3, "refuse": 4}
CLOCK = "DATETIME('now', '+9 hours')"
ACK_STATES = {"success", "failed", "unknown"}


def _audit_json(value):
    """JSON에 허용되지 않는 센서/모델 수치는 null로 기록한다."""
    def safe(obj):
        if isinstance(obj, float) and not math.isfinite(obj):
            return None
        if isinstance(obj, dict):
            return {k: safe(v) for k, v in obj.items()}
        if isinstance(obj, (tuple, list)):
            return [safe(v) for v in obj]
        return obj
    return json.dumps(safe(value), ensure_ascii=False, allow_nan=False)


def build_situation(row, event_id, event, *, environment=None, vision=None, user=None,
                    walk=None, pre_walk_energy=None):
    """팀 DB row → 학습 입력. 존재하지 않는 성인/친밀도는 null, 임의 수치 금지."""
    if event not in EVENT_TYPES:
        raise ValueError("지원하지 않는 LLM 이벤트")
    row = dict(row)
    traits = json.loads(row["traits_json"]) if isinstance(row.get("traits_json"), str) else row.get("traits_json")
    if not isinstance(traits, dict):
        raise ValueError("traits_json 객체 필요")
    character = CHARACTERS.get(row.get("character_code"))
    if character is None or type(row.get("sleeping")) is not int or row["sleeping"] not in (0, 1):
        raise ValueError("캐릭터 코드 또는 수면 상태 오류")
    if isinstance(environment, (tuple, list)) and len(environment) == 2:
        env = dict(zip(("temp", "humidity"), environment))
    elif isinstance(environment, dict):
        env = {"temp": environment.get("temp"), "humidity": environment.get("humidity")}
    else:
        env = {"temp": None, "humidity": None}
    if event == "food_seen":
        v = {"food": None, "conf": 0.0, "person": None} if vision is None else {
            "food": vision.get("food"), "conf": vision.get("conf"), "person": vision.get("person")}
    else:
        v = {"food": None, "conf": 0.0, "person": None}
    w = None
    energy = row["energy"]
    if event == "walk_return":
        if not isinstance(walk, dict) or type(pre_walk_energy) is not int or not 0 <= pre_walk_energy <= 100:
            raise ValueError("산책은 정산 전 체력과 엔진 정산 결과 필요")
        w = {"session_id": walk.get("session_id"), "campus_minutes": walk.get("campus_minutes"),
             "places": walk.get("places", walk.get("place_ids")), "hp_gain": walk.get("hp_gain")}
        energy = pre_walk_energy
    return {"event_id": event_id, "event": event, "vision": v, "env": env,
            "shake": event == "shake", "walk": w,
            "pet": {"pet_id": row["pet_id"], "name": row["name"], "character": character,
                    "adult": row.get("adult"), "traits": {"appetite": traits.get("appetite"),
                    "active": traits.get("activity"), "grumpy": traits.get("pickiness")},
                    "likes": traits.get("liked_foods"), "dislikes": traits.get("disliked_foods"),
                    "satiety": row["satiety"], "happiness": row["happiness"], "energy": energy,
                    "intimacy": row.get("intimacy"), "sleeping": bool(row["sleeping"])}, "user": user}


def binary_action(call, *, allow_degraded=False):
    """검증된 호출 → Nano ACTION 인자. allow_degraded는 구형 LED·부저 코드 호환 모드.

    반환 (args 또는 None, 손실 목록). get_status는 물리 명령 없는 조회.
    """
    name, a = call["name"], call["arguments"]
    if name == "feed":
        return (3, 1, 1), []
    if name == "set_sleep":
        return ((4, 0, 0) if a["on"] else (0, 0, 0)), []
    if name == "get_status":
        return None, []
    if name != "react":
        raise ValueError("지원하지 않는 함수")
    emotion, color, pattern, sound = (a[k] for k in ("emotion", "led", "pattern", "sound"))
    if emotion not in ANIMATION or sound not in SOUNDS or color not in LED_COLORS or pattern not in LED_PATTERNS:
        raise ValueError("지원하지 않는 react 인자")
    if not allow_degraded:
        led = LED_COLORS.index(color) + 8 * LED_PATTERNS.index(pattern)
        return (ANIMATION[emotion], led, SOUNDS[sound]), []
    losses = []
    led = {"off": 0, "green": 1, "red": 2}.get(color)
    if led is None:
        led = 2 if emotion in ("refuse", "hungry") or sound == "warn" else (1 if emotion in ("happy", "play") else 0)
        losses.append(f"led:{color}->{('off','green','red')[led]}")
    if pattern != "on":
        losses.append(f"pattern:{pattern}->on (바이너리 규격 미지원)")
    buzzer = {"none": 0, "warn": 2, "refuse": 2, "happy": 0}[sound]
    if sound == "happy":
        losses.append("sound:happy->none")
    elif sound in ("warn", "refuse"):
        losses.append(f"sound:{sound}->warning (공통 경고음)")
    return (ANIMATION[emotion], led, buzzer), losses


def state_args(row):
    return (CHARACTER_IDS[CHARACTERS[row["character_code"]]], row["satiety"], row["happiness"], row["energy"], row["sleeping"])


class AIEventBridge:
    """실행 예정/실제 결과를 분리해 기존 SQLite에 저장하는 선택형 통합 모듈.

    send(code,args) -> success/failed/unknown 또는 {status,cmd_id}. ACK는 전송 담당이 판별한다.
    기존 엔진이 산책 정산/흔들기 보상, 큐, BLE cmd_id를 소유한다.
    """
    def __init__(self, database, runtime=None, *, allow_degraded=False):
        self.database = Path(database).resolve().as_uri() + "?mode=rw"
        self.runtime = runtime if runtime is not None else LLMRuntime()
        self.allow_degraded = allow_degraded
        self.lock = RLock()

    def _connect(self):
        db = sqlite3.connect(self.database, uri=True, timeout=2)
        db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _active(db):
        row = db.execute("""SELECT * FROM pets WHERE delete_yn='N' AND pet_id=(
            SELECT pet_id FROM active_pet WHERE selection_id=1 AND delete_yn='N')""").fetchone()
        if row is None:
            raise ValueError("활성 펫 없음")
        return dict(row)

    def run_event(self, event_id, event, send, *, environment=None, vision=None, user=None,
                  walk=None, pre_walk_energy=None, request_id=None, walking=False, publish=None, is_active=None, input_error=None):
        """새 이벤트 전용. 동일 event_id/request_id는 재실행하지 않는다.

        publish(topic,payload)는 커밋 뒤 호출(선택). 반환값 status는 팀 DB 규격.
        이미 다른 엔진에서 pending으로 접수한 웹 요청은 이 함수로 재접수하지 않는다.
        """
        if not isinstance(event_id, str) or not event_id:
            raise ValueError("안정적인 event_id 필요")
        if request_id is not None and (event != "user_command" or not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", request_id)):
            raise ValueError("request_id는 웹 명령 전용 식별자")
        if event == "user_command" and (not isinstance(user, str) or not 1 <= len(user.strip()) <= 500):
            raise ValueError("자연어 명령 1~500자 필요")
        with self.lock:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                previous = db.execute("SELECT event_id,execution_status FROM game_events WHERE event_id=? OR (? IS NOT NULL AND request_id=?)",
                                      (event_id, request_id, request_id)).fetchone()
                if previous is not None:
                    return {"duplicate": True, "event_id": previous["event_id"], "db_status": previous["execution_status"], "output_text": ""}
                before = self._active(db)
                situation = build_situation(before, event_id, event, environment=environment, vision=vision,
                                            user=user, walk=walk, pre_walk_energy=pre_walk_energy)
                db.execute("""INSERT INTO game_events(event_id,request_id,pet_id,event_type,input_json,execution_status)
                            VALUES(?,?,?,?,?,'processing')""", (event_id, request_id, before["pet_id"], EVENT_TYPES[event],
                                                                  _audit_json(situation)))
            try:
                if input_error:
                    # 인식 서비스 장애는 인식 실패(F2)와 구분. LLM/장치 호출 없이 실패 기록.
                    raise ValueError(input_error)
                rec = self.runtime.ask(situation)
            except Exception as exc:
                # 서버 모델 불일치 등: 규칙으로 숨겨서 실행하지 않고 실패 기록.
                rec = {"event_id": event_id, "event": event, "model_version": getattr(self.runtime, "version", None),
                       "predicted_call": [], "predicted_text": "", "executed_call": None, "executed_text": "",
                       "validation_status": "fallback", "correction_reason": [input_error or f"runtime:{type(exc).__name__}"],
                       "planned_actions": [], "wake_before": False, "execution_results": {"wake": None, "call": None},
                       "execution_status": "failed", "output_text": ""}
                return self._finish(before, before.copy(), situation, rec, "failed", request_id, send, publish, [])
            if is_active is not None and not is_active():
                rec.update(execution_status="failed", output_text="", execution_error="session_closed")
                return self._finish(before, before.copy(), situation, rec, "failed", request_id, send, publish, [])
            # LLM 대기 중 다른 상태 변화가 있었으면 낡은 판단으로 장치를 제어하지 않는다.
            with closing(self._connect()) as db:
                if self._active(db) != before:
                    rec.update(execution_status="failed", output_text="", execution_error="stale_pet_state")
                    return self._finish(before, before.copy(), situation, rec, "failed", request_id, send, publish, [], check_state=False)
            after = before.copy()
            transport_results = []
            mapping_losses = []

            def send_packet(stage, code, args):
                cmd_id = None
                try:
                    response = send(code, args)
                    if isinstance(response, dict):
                        status, cmd_id = response.get("status"), response.get("cmd_id")
                    else:
                        status = response
                    if status not in ACK_STATES:
                        status = "unknown"
                except Exception:
                    status = "unknown"
                transport_results.append({"stage": stage, "code": int(code), "cmd_id": cmd_id,
                                          "args": list(args), "status": status})
                return status == "success"

            def sleep_transition(target, stage, args):
                # 바이너리 규격에서 STATE가 실제 sleeping 표시를 동기화한다.
                # ACTION ACK뿐 아니라 STATE ACK가 확인되어야 다음 단계로 진행한다.
                candidate = after.copy()
                candidate["sleeping"] = int(target)
                if after["sleeping"] and not target:
                    with closing(self._connect()) as db:
                        row = db.execute("""SELECT CAST(strftime('%s','now') AS INTEGER)-
                            CAST(strftime('%s',created_at,'-9 hours') AS INTEGER) FROM game_events
                            WHERE pet_id=? AND event_type='sleep_started' AND delete_yn='N'
                            ORDER BY created_at DESC LIMIT 1""", (before["pet_id"],)).fetchone()
                    minutes = max(0, row[0] or 0)//60 if row else 0
                    candidate["happiness"] = min(100, after["happiness"] + minutes//10)
                if not send_packet(stage, CommandCode.ACTION, args):
                    return False
                if not send_packet(stage + "_state", CommandCode.STATE, state_args(candidate)):
                    return False
                after.update(candidate)
                return True

            def wake():
                if walking:
                    return False
                return sleep_transition(False, "wake", (0, 0, 0))

            def call_fn(call):
                name = call["name"]
                if name == "feed" and walking:
                    return False
                if name == "set_sleep" and call["arguments"]["on"] and walking:
                    return False
                try:
                    args, losses = binary_action(call, allow_degraded=self.allow_degraded)
                except ValueError as exc:
                    rec["execution_error"] = str(exc)
                    return False
                mapping_losses.extend(losses)
                if name == "set_sleep":
                    return sleep_transition(call["arguments"]["on"], "call", args)
                if args is not None and not send_packet("call", CommandCode.ACTION, args):
                    return False
                if name == "feed":
                    after["satiety"] = min(100, after["satiety"] + 20)
                return True

            # 잘못된 입력/의도 불명 서버 오류는 무응답 처리이며 정상 성공으로 집계하지 않는다.
            blocked = rec.get("validation_status") == "fallback" and not rec.get("expected_rule") and not rec.get("executed_call") and not rec.get("executed_text")
            execute(rec, wake, call_fn)
            status = "failed" if blocked or rec["execution_status"] == "failed" else "success"
            if any(r["status"] == "unknown" for r in transport_results):
                status = "unknown"
            rec["mapping_losses"] = mapping_losses
            rec["transport_results"] = transport_results
            return self._finish(before, after, situation, rec, status, request_id, send, publish, transport_results)

    def _finish(self, before, after, situation, rec, status, request_id, send, publish, transport_results, *, check_state=True):
        # 반영 대상은 ACK가 확인된 단계만. wake 성공 + feed 실패이면 wake만 저장.
        event_id = situation["event_id"]
        pet_id = before["pet_id"]
        changed = any(after[k] != before[k] for k in ("satiety", "sleeping"))
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if check_state and self._active(db) != before:
                status = "unknown" if transport_results else "failed"
                rec.update(output_text="", execution_error="state_changed_before_commit")
                changed = False
            if changed:
                if not before["sleeping"] and after["sleeping"]:
                    db.execute("INSERT INTO game_events(event_id,pet_id,event_type,input_json,execution_status) VALUES(?,?,'sleep_started','{}','success')", (uuid4().hex, pet_id))
                db.execute(f"UPDATE pets SET satiety=?,happiness=?,sleeping=?,updated_at={CLOCK} WHERE pet_id=? AND delete_yn='N'",
                           (after["satiety"], after["happiness"], after["sleeping"], pet_id))
            needs_sync = changed and after["satiety"] != before["satiety"]
            rec["db_status"] = status
            if status != "success":
                rec["output_text"] = ""  # 성공 대사 차단
            # 웹 API는 최종 실패에도 시스템 보고를 필요로 한다. 캐릭터 대사와 구분한다.
            report = rec.get("output_text") or ("기기 실행 결과를 확인하지 못했습니다." if status == "unknown" else "요청을 완료하지 못했습니다." if status == "failed" else "")
            if status != "success" and request_id is not None:
                rec["system_report"] = report
            else:
                report = (rec.get("output_text") or None) if request_id is None else (rec.get("output_text") or "")
            # 기존 DB의 검증 enum은 corrected를 지원하지 않음. 원본 값은 input_json.ai_result에 유지.
            valid = rec.get("validation_status")
            db_validation = "fallback" if valid == "corrected" else valid
            actual = rec.get("executed_call") if rec.get("execution_results", {}).get("call") == "acked" else None
            payload = {**situation, "ai_result": rec}
            # 웹에는 실제 본 동작만 표시한다. 먹기 전 깨우기, 조회, 모델 제안은 제외한다.
            for packet in transport_results:
                if (actual and packet["stage"] == "call" and packet["code"] == CommandCode.ACTION
                        and packet["status"] == "success"):
                    payload["animation_id"] = packet["args"][0]
                    if status == "success" and report is None:
                        report = ""
            db.execute(f"""UPDATE game_events SET input_json=?,function_name=?,function_args_json=?,
                        validation_status=?,execution_status=?,report_text=?,updated_at={CLOCK}
                        WHERE event_id=? AND execution_status='processing'""",
                       (_audit_json(payload), actual["name"] if actual else None,
                        json.dumps(actual["arguments"], ensure_ascii=False) if actual else None,
                        db_validation, "processing" if needs_sync else status, None if needs_sync else report, event_id))
        # 먹기 성공은 DB에 먼저 반영. STATE 동기화 실패가 물리 먹기를 되돌리지는 않지만
        # 전체 완료 대사는 억제하고 실제 단계별 결과를 보존한다.
        if needs_sync:
            cmd_id = None
            try:
                response = send(CommandCode.STATE, state_args(after))
                if isinstance(response, dict):
                    sync, cmd_id = response.get("status"), response.get("cmd_id")
                else:
                    sync = response
                sync = sync if sync in ACK_STATES else "unknown"
            except Exception:
                sync = "unknown"
            rec["state_sync_status"] = sync
            transport_results.append({"stage": "state_sync", "code": int(CommandCode.STATE), "cmd_id": cmd_id,
                                      "args": list(state_args(after)), "status": sync})
            if sync != "success":
                status = sync
                rec.update(db_status=status, output_text="")
                if request_id is not None:
                    report = "기기 상태 표시를 확인하지 못했습니다."
                    rec["system_report"] = report
                else:
                    report = None
            with closing(self._connect()) as db, db:
                db.execute(f"UPDATE game_events SET input_json=?,execution_status=?,report_text=?,updated_at={CLOCK} WHERE event_id=? AND execution_status='processing'",
                           (_audit_json(payload), status, report, event_id))
        if changed and publish:
            publish("boodi/pet/state", {k: after[k] for k in ("pet_id", "name", "satiety", "happiness", "energy", "sleeping")})
        if publish and report:
            msg = {"event_id": event_id, "text": report}
            if request_id is not None:
                msg.update(request_id=request_id, execution_status=status)
            publish("boodi/chat/out", msg)
        return rec
