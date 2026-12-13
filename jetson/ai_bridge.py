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

from llm.report import TAIL, build_facts, compose, confirmed_note, proposed_call, result_note, template
from llm.runtime import LLMRuntime, execute
from simulator.ble_codec import CommandCode

CHARACTERS = {"sangsang_bugi": "boogi", "boogi": "boogi", "nyangi": "nyangi", "sangjji": "sangjji"}
CHARACTER_IDS = {"boogi": 1, "nyangi": 2, "sangjji": 3}
SHORT_WALK_LINES = {
    "boogi": "짧아도 같이 걸으니 좋았어. 다음엔 조금 더 걷자 부기!",
    "nyangi": "벌써 돌아왔어? 다음엔 좀 더 오래 걷자 냥!",
    "sangjji": "이제 막 신났는데! 다음엔 한 바퀴 더 돌자 찌!",
}
EVENT_TYPES = {"food_seen": "feed", "user_command": "user_command", "env_change": "env_change",
               "shake": "shake", "tick": "tick", "walk_return": "walk_return"}
ANIMATION = {"idle": 0, "happy": 1, "hungry": 2, "refuse": 5, "play": 6}
LED_COLORS = ("off", "green", "red", "blue", "yellow", "cyan", "purple", "white")
LED_PATTERNS = ("on", "slow", "fast")
SOUNDS = {"none": 0, "warn": 2, "happy": 3, "refuse": 4}
CLOCK = "DATETIME('now', '+9 hours')"
ACK_STATES = {"success", "failed", "unknown"}
EXPIRED_REPORT = "기기와 연결되지 않아 요청을 처리하지 못했습니다."
INTERRUPTED_REPORT = "기기 실행 결과를 확인하지 못했습니다."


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


def short_walk_line(situation):
    """정산에서 버림 처리된 교내 체류 시간만 대사에 반영한다."""
    if situation.get("event") != "walk_return":
        return None
    walk = situation["walk"]
    seconds = situation.get("_report", {}).get("campus_seconds")
    if (type(seconds) is int and 0 < seconds < 60 and walk["campus_minutes"] == 0
            and not walk["places"] and walk["hp_gain"] == 0):
        return SHORT_WALK_LINES.get(situation["pet"]["character"])
    return None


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
    PLAY_WAIT 성공 시에는 입력 대기 결과 play_result(shaken/timeout)도 전달한다.
    """
    def __init__(self, database, runtime=None, *, allow_degraded=False, report=False):
        self.database = Path(database).resolve().as_uri() + "?mode=rw"
        self.runtime = runtime if runtime is not None else LLMRuntime()
        self.allow_degraded = allow_degraded
        # 기본(report=False, 방법 B): ACK로 확인된 1회차 대사 + Python이 붙인 실제 결과. LLM 추가 호출 없음.
        # 보고는 실행·커밋 뒤에만 생성한다. exp04는 조회와 실패·미확인 예시도 학습했다.
        self.report = report
        self.extended_report = report and getattr(self.runtime, "profile", None) == "exp04"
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
                  walk=None, pre_walk_energy=None, request_id=None, walking=False, publish=None, is_active=None, input_error=None,
                  report_extra=None):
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
                if report_extra:
                    situation["_report"] = dict(report_extra)   # 보고에만 쓰는 엔진 확정값 (예: 흔들기 보상 전후)
                db.execute("""INSERT INTO game_events(event_id,request_id,pet_id,event_type,input_json,execution_status)
                            VALUES(?,?,?,?,?,'processing')""", (event_id, request_id, before["pet_id"], EVENT_TYPES[event],
                                                                  _audit_json(situation)))
            return self._process(before, situation, request_id, send, walking=walking, publish=publish,
                                 is_active=is_active, input_error=input_error)

    # ---------------- 웹 요청: 접수(pending, command_processor) → 한 번만 실행 ----------------
    # 접수는 jetson/command_processor.py가 game_events에 input_json={"text": ...}, pending으로 저장한다.
    @staticmethod
    def _model_input(situation):
        """모델에 보내는 상황 JSON. 웹 요청 원문(text)과 보고용 확정값(_report)은 모델에 보내지 않는다."""
        return {k: v for k, v in situation.items() if k not in ("text", "_report")}

    def pending_events(self):
        """실행을 기다리는 웹 요청 event_id (접수 순)."""
        with closing(self._connect()) as db:
            return [r[0] for r in db.execute("""SELECT event_id FROM game_events WHERE execution_status='pending'
                AND event_type='user_command' AND request_id IS NOT NULL AND delete_yn='N' ORDER BY created_at, rowid""")]

    def expire_pending(self, max_age_seconds):
        """오래된 pending 요청을 실행하지 않고 failed로 닫는다. 반환 [(event_id, request_id)]."""
        seconds = int(max_age_seconds)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(f"""SELECT event_id,request_id FROM game_events WHERE execution_status='pending'
                AND event_type='user_command' AND delete_yn='N'
                AND created_at <= DATETIME('now', '+9 hours', '-{seconds} seconds')""").fetchall()
            for r in rows:
                db.execute(f"""UPDATE game_events SET execution_status='failed',report_text=?,updated_at={CLOCK}
                            WHERE event_id=? AND execution_status='pending'""", (EXPIRED_REPORT, r["event_id"]))
        return [(r["event_id"], r["request_id"]) for r in rows]

    def recover_interrupted(self):
        """런타임 시작 시 이전 실행에서 processing으로 남은 행을 unknown으로 닫는다. 자동 재실행하지 않는다."""
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute(f"""UPDATE game_events SET execution_status='unknown',
                report_text=CASE WHEN request_id IS NOT NULL THEN ? ELSE report_text END,updated_at={CLOCK}
                WHERE execution_status='processing' AND delete_yn='N'""", (INTERRUPTED_REPORT,))
            return cur.rowcount

    def run_pending_event(self, event_id, send, *, environment=None, walking=False, publish=None, is_active=None,
                          camera_session=None, capture_food=None, walk_id=None):
        """이미 접수된(pending) 웹 요청을 한 번만 실행한다. 산책 제어는 기기에 직접 요청한다.

        pending → processing 전환은 한 트랜잭션에서 조건부 UPDATE로 한 번만 한다. 이미 처리 중이거나 끝난
        요청은 duplicate로 돌려주고 장치에 보내지 않는다. 접수 뒤 활성 펫이 바뀌었으면 실행하지 않는다.
        """
        with self.lock:
            with closing(self._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("""SELECT event_id,request_id,pet_id,event_type,input_json,execution_status,
                    created_at > DATETIME('now', '+9 hours', '-10 seconds') AS fresh
                    FROM game_events WHERE event_id=? AND delete_yn='N'""", (event_id,)).fetchone()
                if row is None or row["event_type"] != "user_command" or row["request_id"] is None \
                        or row["execution_status"] != "pending":
                    return {"duplicate": True, "event_id": event_id,
                            "db_status": row["execution_status"] if row else None, "output_text": ""}
                if db.execute(f"""UPDATE game_events SET execution_status='processing',updated_at={CLOCK}
                        WHERE event_id=? AND execution_status='pending'""", (event_id,)).rowcount != 1:
                    return {"duplicate": True, "event_id": event_id, "db_status": "processing", "output_text": ""}
                request_id = row["request_id"]
                camera = False
                walk_command = False
                finish_id = None
                try:
                    accepted = json.loads(row["input_json"])
                    text = accepted.get("text", accepted.get("user"))
                    camera = "camera_session" in accepted
                    walk_command = "walk_session" in accepted
                    finish_id = accepted.get("finish_id")
                except (TypeError, ValueError, AttributeError):
                    text = None
                before = self._active(db)
                error = None
                if before["pet_id"] != row["pet_id"]:
                    error = "pet_changed"
                elif not isinstance(text, str) or not 1 <= len(text.strip()) <= 500:
                    error = "invalid_request"
                elif walk_command and (camera or not row["fresh"] or not camera_session
                                       or accepted["walk_session"] != camera_session
                                       or before["sleeping"] or (is_active and not is_active())
                                       or walking != (finish_id is not None)
                                       or (finish_id is not None and
                                           (type(finish_id) is not int or finish_id != walk_id))):
                    error = "walk_unavailable"
                elif camera and (not row["fresh"] or not camera_session or accepted["camera_session"] != camera_session
                                 or walking or capture_food is None or (is_active and not is_active())):
                    error = "camera_unavailable"
                event = "food_seen" if camera else "user_command"
                if error is None:
                    # 중복 접수 비교를 위해 원래 text를 완료 뒤에도 유지한다 (jetson-web-data.md 3).
                    situation = {**build_situation(before, event_id, event, environment=environment,
                                                   user=None if camera else text),
                                 "text": text}
                    db.execute("UPDATE game_events SET input_json=? WHERE event_id=?", (_audit_json(situation), event_id))
                else:
                    situation = {"event_id": event_id, "event": event, "text": text}
            if error is not None:
                rec = {"event_id": event_id, "event": event, "predicted_call": [], "executed_call": None,
                       "executed_text": "", "validation_status": "fallback", "correction_reason": [error],
                       "planned_actions": [], "execution_results": {"wake": None, "call": None},
                       "execution_status": "failed", "output_text": "", "execution_error": error}
                return self._finish(before, before.copy(), situation, rec, "failed", request_id, send, publish, [],
                                    check_state=False)
            if walk_command:
                # 기기 명령의 성공만 보고하고 체력 정산은 Nano의 산책 요약을 기다린다.
                ending = finish_id is not None
                code = CommandCode.WALK_FINISH if ending else CommandCode.WALK_START
                args = (finish_id,) if ending else ()
                try:
                    response = send(code, args)
                except (ConnectionError, TimeoutError, OSError):
                    response = {}
                status = response.get("status")
                if status not in ("success", "failed"):
                    status = "unknown"
                packets = [{"stage": "walk_finish" if ending else "walk_start", "code": int(code),
                            "cmd_id": response.get("cmd_id"), "args": list(args), "status": status}]
                rec = {"event_id": event_id, "event": event, "executed_call": None,
                       "transport_results": packets, "execution_status": status,
                       "output_text": "산책을 마쳤어요." if ending else "산책을 시작했어요!"}
                return self._finish(before, before.copy(), situation, rec, status, request_id, send, publish, packets)
            # 선점한 웹 요청만 카메라를 사용하고 촬영 중에는 DB 쓰기 잠금을 잡지 않는다.
            if camera:
                vision, error = capture_food()
                situation = {**build_situation(before, event_id, event, environment=environment, vision=vision),
                             "text": text}
            return self._process(before, situation, request_id, send, walking=walking, publish=publish,
                                 is_active=is_active, input_error=error)

    def _process(self, before, situation, request_id, send, *, walking=False, publish=None, is_active=None,
                 input_error=None):
        """processing으로 기록된 이벤트 한 건: LLM 판단 → Guard → BLE 실행 → 결과 확정."""
        event_id, event = situation["event_id"], situation["event"]
        try:
            if input_error:
                # 인식 서비스 장애는 인식 실패(F2)와 구분. LLM/장치 호출 없이 실패 기록.
                raise ValueError(input_error)
            rec = self.runtime.ask(self._model_input(situation))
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
                if code == CommandCode.PLAY_WAIT and status == "success":
                    result = response.get("play_result") if isinstance(response, dict) else None
                    if result in ("shaken", "timeout"):
                        rec["play_result"] = result
                    else:
                        status = "unknown"  # 대기 시작 ACK만으로는 흔들림을 확인할 수 없다.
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
            web_play = event == "user_command" and name == "react" and call["arguments"]["emotion"] == "play"
            if web_play:
                if walking or after["sleeping"] or not send_packet("play_wait", CommandCode.PLAY_WAIT, ()):
                    return False
                if rec["play_result"] == "timeout":
                    rec["executed_call"] = {"name": "react", "arguments": {
                        "emotion": "play", "led": "purple", "pattern": "fast", "sound": "none"}}
                    return True
                # 놀이 대기 중인 Nano가 이 명령에 연결한 첫 흔들림이다. 일반 SHAKE 보상과 중복되지 않는다.
                args = (ANIMATION["happy"], 22, SOUNDS["happy"])
            if args is not None and not send_packet("call", CommandCode.ACTION, args):
                return False
            if web_play:
                after["happiness"] = min(100, after["happiness"] + 5)
            if name == "feed":
                after["satiety"] = min(100, after["satiety"] + 20)
            return True

        # 잘못된 입력/의도 불명 서버 오류는 무응답 처리이며 정상 성공으로 집계하지 않는다.
        # validate 모드의 서버 오류(llm_failed)는 규칙으로 대신 판단하지 않으므로 실패로 기록한다.
        blocked = rec.get("validation_status") == "fallback" and not rec.get("executed_call") and not rec.get("executed_text") \
            and (not rec.get("expected_rule") or rec.get("llm_failed"))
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
        changed = any(after[k] != before[k] for k in ("satiety", "sleeping", "happiness"))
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
            needs_sync = changed and (after["satiety"] != before["satiety"] or rec.get("play_result") == "shaken")
            rec["db_status"] = status
            if status != "success":
                rec["output_text"] = ""  # 성공 대사 차단
            # 웹 API는 최종 실패에도 시스템 보고를 필요로 한다. 캐릭터 대사와 구분한다.
            report = rec.get("output_text") or ("기기 실행 결과를 확인하지 못했습니다." if status == "unknown" else "요청을 완료하지 못했습니다." if status == "failed" else "")
            if status != "success":
                if status == "failed" and "vision_unavailable" in (rec.get("correction_reason") or []):
                    report = "웹캠에서 음식 인식 결과를 받지 못했어요. 잠시 후 다시 시도해 주세요."
                # 부분 실행: ACK로 확인되고 DB에 반영된 단계만 알린다 (예: 깨우기만 성공).
                note = confirmed_note(rec, before, after) if changed else ""
                if note:
                    rec["confirmed_note"] = note
                    if request_id is not None:
                        report = f"{report} ({note})"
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
            # 선행 깨우기 실패, 실행 전 차단, 표시 동기화 실패는 본 동작 실패와 구분한다.
            brief = short_walk_line(situation) if status == "success" else None
            timed_out = status == "success" and rec.get("play_result") == "timeout"
            if timed_out:
                tail = TAIL[situation["pet"]["character"]]
                brief = f"다음에 같이 놀자 {tail}~"
            if brief:
                report = rec["output_text"] = brief
                rec["report"] = {"source": "template", "reason": "play_timeout" if timed_out else "short_campus_walk"}
            reportable = not brief and status == "success" and actual is not None and actual["name"] != "get_status"
            unsuccessful_call = (
                status in ("failed", "unknown") and not rec.get("execution_error")
                and rec.get("execution_results", {}).get("call") == "failed"
                and any(p["stage"] == "call" and p["status"] == status for p in transport_results)
            )
            lookup = status == "success" and actual is not None and actual["name"] == "get_status"
            defer_report = (self.report and reportable) or (self.extended_report and (lookup or unsuccessful_call))
            if reportable and not defer_report:
                # 방법 B: ACK로 확인된 1회차 캐릭터 대사 + Python이 붙인 실제 행동·DB 확정 상태.
                facts = build_facts(situation, rec, before, after, status)
                line = template(facts) if rec.get("play_result") == "shaken" else rec.get("output_text") or template(facts)
                note = result_note(facts)
                report = compose(line, note) or report
                rec["output_text"] = report
                rec["report"] = {"source": "first_call" if line == rec.get("executed_text") else "template", "note": note}
            deferred = needs_sync or defer_report
            db.execute(f"""UPDATE game_events SET input_json=?,function_name=?,function_args_json=?,
                        validation_status=?,execution_status=?,report_text=?,updated_at={CLOCK}
                        WHERE event_id=? AND execution_status='processing'""",
                       (_audit_json(payload), actual["name"] if actual else None,
                        json.dumps(actual["arguments"], ensure_ascii=False) if actual else None,
                        db_validation, "processing" if deferred else status, None if deferred else report, event_id))
        # 먹기와 놀이 보상은 DB에 먼저 반영. STATE 동기화 실패가 물리 동작을 되돌리지는 않지만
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
                note = confirmed_note(rec, before, after)   # 먹기는 반영됐지만 기기 표시는 미확인
                rec["confirmed_note"] = note
                if request_id is not None:
                    report = "기기 상태 표시를 확인하지 못했습니다." + (f" ({note})" if note else "")
                    rec["system_report"] = report
                else:
                    report = None
        # 2차 호출: DB 반영·STATE 동기화까지 확정된 실제 결과로 보고한다. 실패해도 물리 동작은 다시 보내지 않는다.
        if defer_report and (status == "success" or unsuccessful_call):
            facts = build_facts(situation, rec, before, after, status)
            try:
                text, info = self.runtime.report(facts, self._model_input(situation), proposed_call(rec))
            except Exception as exc:
                text, info = None, {"problems": [f"report_error:{type(exc).__name__}"]}
            if status == "success":
                note = result_note(facts)
                first = None if rec.get("play_result") == "shaken" else rec.get("executed_text")
                line = text or first or template(facts)
                source = "llm" if text else ("first_call" if first else "template")
                report = compose(line, note) or report
                rec["output_text"] = report
            else:
                # 1차 대사는 실행 전 추측이다. 실패·유실 시에는 절대로 대체 대사로 쓰지 않는다.
                note = rec.get("confirmed_note", "")
                source = "llm" if text else "system"
                if text:
                    report = compose(text, f"({note})" if note else "")
                    rec["output_text"] = report
                elif not report:
                    fallback = INTERRUPTED_REPORT if status == "unknown" else "요청을 완료하지 못했습니다."
                    report = compose(fallback, f"({note})" if note else "")
                    rec["system_report"] = report
            rec["report"] = {"facts": facts, "source": source, "note": note, **info}
        if deferred:
            with closing(self._connect()) as db, db:
                db.execute(f"UPDATE game_events SET input_json=?,execution_status=?,report_text=?,updated_at={CLOCK} WHERE event_id=? AND execution_status='processing'",
                           (_audit_json(payload), status, report, event_id))
        if changed and publish:
            publish("boodi/pet/state", {k: after[k] for k in ("pet_id", "name", "satiety", "happiness", "energy", "sleeping")})
        # 웹에서는 대사가 비어 있어도 결과 조회와 다음 시도를 위해 완료 알림이 필요하다.
        if publish and (report or request_id is not None):
            msg = {"event_id": event_id, "text": report}
            if request_id is not None:
                msg.update(request_id=request_id, execution_status=status)
            publish("boodi/chat/out", msg)
        return rec
