"""부디버디 LLM 입력용 판단 힌트 (exp03). 엔진과 학습 데이터 변환이 **이 파일 하나를 같이 쓴다**.

힌트는 센서·상태 숫자를 기준값과 비교한 결과(true / false / null)만 담는다.
어떤 함수를 부를지, 먹을지 말지, 규칙 번호, 사용자 의도 같은 판단 결과는 넣지 않는다. 판단은 LLM이 한다.

엔진에서 쓰는 법 (LLM 요청 직전):
    from llm.hints import prepare_input
    situation, issues = prepare_input(situation)   # 입력 정리 + hint를 맨 끝에 붙인 복사본
    # issues: 비정상 입력 목록 (guard.py가 기록·판단에 사용)

입력 정리 규칙 (sanitize)
- 숫자 모양 문자열("31", "0.8")은 숫자로 바꾼다. 정상 데이터는 바뀌지 않는다.
- 숫자로 못 바꾸는 값, NaN, Infinity, true/false(불리언)는 null로 바꾼다.
- 범위 밖 값은 null: 포만감·행복도·체력·친밀도·습도·성격 0~100, 신뢰도 0~1, 온도 -40~85℃,
  산책 시간 0~1440분, 회복량 0~40. 등록되지 않은 방문 지점이 있으면 places는 null.
- env·vision·walk·pet·traits가 객체가 아니면 null로 바꾼다. 어떤 입력에도 예외를 내지 않는다.
- 산책 회복량이 산책 기록·정산 전 체력으로 계산한 값과 다르면 issues에 남긴다 (값은 바꾸지 않음, 정산은 엔진 몫).
- 좋아함·싫어함 목록이 없거나 문자열 목록이 아니면 null.
- 음식: null(인식 실패), "multiple"(여러 개), 5종 음식은 그대로. 그 밖의 값은 등록되지 않은 음식으로 보고 issues에 남긴다.
- 값을 모르면 정상이라고 가정하지 않는다. 그 값을 쓰는 힌트는 null이 된다.
null로 바꾼 값은 입력 JSON에서도 null이 되므로 원래 수치와 힌트가 서로 어긋나지 않는다.
"""
import copy
import math
import re

try:   # 패키지로 import (llm.hints) / 스크립트에서 직접 import (hints) 둘 다 지원
    from . import thresholds as T
except ImportError:
    import thresholds as T

_INT_RE = re.compile(r"[+-]?\d+")


def to_number(v, lo=None, hi=None):
    """숫자로 바꿀 수 있고 범위 안이면 숫자, 아니면 None. 불리언은 숫자로 보지 않는다."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        x = v
    elif isinstance(v, str):
        s = v.strip()
        try:
            x = int(s) if _INT_RE.fullmatch(s) else float(s)
        except ValueError:
            return None
    else:
        return None
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if lo is not None and not (lo <= x <= hi):
        return None
    return x


def _str_list(v):
    if isinstance(v, list) and all(isinstance(s, str) for s in v):
        return v
    return None


def _fix(d, key, lo, hi, path, issues, required=True):
    """d[key]를 숫자로 정리. 바뀌거나 비정상이면 issues에 기록."""
    if not isinstance(d, dict):
        return
    if key not in d:
        if required:
            issues.append(f"{path}: 없음")
        return
    old = d[key]
    new = to_number(old, lo, hi)
    if new is None and old is not None:
        issues.append(f"{path}: {old!r} → null (숫자가 아니거나 범위 밖)")
    elif new is None and required:
        issues.append(f"{path}: null")
    elif new is not None and (type(new) is not type(old) or new != old):
        issues.append(f"{path}: {old!r} → {new!r} (숫자로 변환)")
    d[key] = new


def _dict_or_none(y, key, path, issues, required):
    """y[key]가 dict가 아니면 None으로 바꾸고 기록."""
    v = y.get(key)
    if isinstance(v, dict):
        return v
    if v is None:
        if required:
            issues.append(f"{path}: 없음")
    else:
        issues.append(f"{path}: {type(v).__name__} → null (객체가 아님)")
    y[key] = None
    return None


def sanitize(x: dict):
    """입력 JSON 정리. 반환: (정리한 복사본, 비정상 입력 목록). 정상 입력은 그대로 돌려준다.
    어떤 자료형이 와도 예외를 내지 않는다 (객체가 아니면 null로 바꾸고 기록)."""
    if not isinstance(x, dict):
        return {"event": None, "pet": None}, [f"입력: {type(x).__name__} (객체가 아님)"]
    y = copy.deepcopy(x)
    issues = []
    ev = y.get("event")
    pet = _dict_or_none(y, "pet", "pet", issues, True)
    env = _dict_or_none(y, "env", "env", issues, ev in ("food_seen", "env_change", "shake", "tick", "user_command", "walk_return"))
    if "vision" in y or ev == "food_seen":
        _dict_or_none(y, "vision", "vision", issues, ev == "food_seen")
    if "walk" in y or ev == "walk_return":
        _dict_or_none(y, "walk", "walk", issues, ev == "walk_return")
    if env is not None:
        _fix(env, "temp", *T.RANGE_TEMP, "env.temp", issues)
        _fix(env, "humidity", *T.RANGE_0_100, "env.humidity", issues)

    if pet is not None:
        for k in ("satiety", "happiness", "energy"):
            _fix(pet, k, *T.RANGE_0_100, f"pet.{k}", issues)
        _fix(pet, "intimacy", *T.RANGE_0_100, "pet.intimacy", issues, required=False)
        tr = _dict_or_none(pet, "traits", "pet.traits", issues, True)
        if tr is not None:
            for k in ("appetite", "active", "grumpy"):
                _fix(tr, k, *T.RANGE_0_100, f"pet.traits.{k}", issues)
        if not isinstance(pet.get("sleeping"), bool):
            issues.append(f"pet.sleeping: {pet.get('sleeping')!r} → null (true/false가 아님)")
            pet["sleeping"] = None
        for k in ("likes", "dislikes"):
            if k in pet and _str_list(pet[k]) is None:
                issues.append(f"pet.{k}: 문자열 목록이 아님 → null")
                pet[k] = None
            elif k not in pet:
                issues.append(f"pet.{k}: 없음")
                pet[k] = None

    v = y.get("vision")
    if ev == "food_seen" and v is not None:
        f = v.get("food")
        if f is not None and not isinstance(f, str):
            issues.append(f"vision.food: {f!r} → null")
            v["food"] = None
        elif isinstance(f, str) and f not in T.FOODS and f != "multiple":
            issues.append(f"vision.food: 등록되지 않은 음식 {f!r}")
        if v.get("food") in T.FOODS:
            _fix(v, "conf", *T.RANGE_CONF, "vision.conf", issues)

    w = y.get("walk")
    if ev == "walk_return" and w is not None:
        _fix(w, "campus_minutes", 0, T.MAX_WALK_MINUTES, "walk.campus_minutes", issues)
        _fix(w, "hp_gain", 0, T.MAX_HP_GAIN, "walk.hp_gain", issues)
        pl = _str_list(w.get("places"))
        if pl is None:
            issues.append(f"walk.places: {w.get('places')!r} → null (문자열 목록이 아님)")
            w["places"] = None
        elif any(p not in T.PLACES for p in pl):
            issues.append(f"walk.places: 등록되지 않은 지점 {[p for p in pl if p not in T.PLACES]} → null")
            w["places"] = None
        # 회복량이 산책 기록과 맞는지 (정산은 엔진이 함. 여기서는 확인만)
        e = (pet or {}).get("energy")
        if None not in (w.get("campus_minutes"), w.get("places"), w.get("hp_gain"), e):
            exp = T.walk_hp_gain(w["campus_minutes"], w["places"], e)
            if exp != w["hp_gain"]:
                issues.append(f"walk.hp_gain: {w['hp_gain']} ≠ 계산값 {exp} (산책 기록·정산 전 체력 기준)")
    return y, issues


def _lt(v, limit):
    return None if v is None else v < limit


def _ge(v, limit):
    return None if v is None else v >= limit


def _le(v, limit):
    return None if v is None else v <= limit


def _hints_clean(y: dict) -> dict:
    """정리된 입력으로 힌트 계산."""
    ev = y.get("event")
    d = lambda v: v if isinstance(v, dict) else {}
    pet = d(y.get("pet"))
    env = d(y.get("env"))
    tr = d(pet.get("traits"))
    temp, hum = env.get("temp"), env.get("humidity")

    if ev == "food_seen":
        v = d(y.get("vision"))
        food = v.get("food")
        real = food in T.FOODS                      # None, "multiple", 미등록 음식은 실제 음식이 아님
        likes, dislikes = pet.get("likes"), pet.get("dislikes")
        liked = (food in likes) if real and likes is not None else None
        disliked = (food in dislikes) if real and dislikes is not None else None
        appetite, satiety = tr.get("appetite"), pet.get("satiety")
        full = None
        if real and appetite is not None and satiety is not None and liked is not None:
            full = satiety >= T.full_threshold(appetite, liked)
        return {
            "low_conf": _lt(v.get("conf"), T.LOW_CONF) if real else None,
            "liked_food": liked,
            "disliked_food": disliked,
            "full_for_food": full,
            "hot": _ge(temp, T.HOT_TEMP),
            "wake_to_eat": _ge(appetite, T.WAKE_TO_EAT_APPETITE),
            "low_appetite_for_heat": _lt(appetite, T.HEAT_REFUSE_APPETITE),
        }

    if ev == "env_change":
        return {"hot": _ge(temp, T.HOT_TEMP), "humid": _ge(hum, T.HUMID), "cold": _le(temp, T.COLD_TEMP)}

    if ev == "tick":
        return {"hungry": _lt(pet.get("satiety"), T.HUNGRY_BELOW),
                "tired": _lt(pet.get("energy"), T.TIRED_BELOW),
                "unhappy": _lt(pet.get("happiness"), T.SULKY_BELOW)}

    if ev == "shake":
        return {"tired": _lt(pet.get("energy"), T.TIRED_BELOW),
                "hot": _ge(temp, T.HOT_TEMP),
                "high_activity": _ge(tr.get("active"), T.HIGH_TRAIT),
                "high_grumpiness": _ge(tr.get("grumpy"), T.HIGH_TRAIT)}

    if ev == "user_command":
        return {"tired": _lt(pet.get("energy"), T.TIRED_BELOW),
                "high_grumpiness": _ge(tr.get("grumpy"), T.HIGH_TRAIT)}

    if ev == "walk_return":
        w = d(y.get("walk"))
        minutes, places, gain = w.get("campus_minutes"), w.get("places"), w.get("hp_gain")
        valid = None
        if minutes is not None and places is not None:
            valid = minutes > 0 or len(places) > 0
        return {"valid_walk": valid,
                "visited_statue": None if places is None else "statue" in places,
                "recovered_energy": None if gain is None else gain > 0}

    return {}


def build_hints(x: dict) -> dict:
    """상황 JSON → 이벤트에 필요한 힌트 dict (입력 정리 후 계산)."""
    return _hints_clean(sanitize(x)[0])


def prepare_input(x: dict):
    """LLM에 보낼 입력 만들기: 정리한 복사본 끝에 hint를 붙인다. 반환 (입력, 비정상 입력 목록)."""
    if isinstance(x, dict):
        x = {k: v for k, v in x.items() if k != "hint"}
    y, issues = sanitize(x)                   # 객체가 아니면 sanitize가 빈 입력과 사유로 바꾼다
    y["hint"] = _hints_clean(y)
    return y, issues


def with_hints(x: dict) -> dict:
    """prepare_input의 입력 부분만 (이전 버전 호환)."""
    return prepare_input(x)[0]
