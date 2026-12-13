"""부디버디 판단 기준값 (한 곳에서 관리).

hints.py(엔진·학습 데이터 공용)와 guard.py가 이 파일을 쓴다.
llm/data_gen/rules.py는 Dataset v3 Final을 만든 원본이라 그대로 두고,
add_hints.py와 guard 자체 테스트가 실행될 때마다 두 파일의 값이 같은지 확인한다.
값을 바꾸면 rules.py도 같이 고치고 데이터를 다시 만들어야 한다.
"""

HUNGRY_BELOW = 30          # 포만감 < 30 → 배고픔
TIRED_BELOW = 20           # 체력 < 20 → 지침
SULKY_BELOW = 30           # 행복도 < 30 → 기분 나쁨
HIGH_TRAIT = 60            # 활발함·까칠함 ≥ 60 → 높음
WAKE_TO_EAT_APPETITE = 50  # 식탐 ≥ 50 → 자다가도 음식 보면 깸
HEAT_REFUSE_APPETITE = 70  # 식탐 < 70 → 더우면 음식 거절할 수 있음 (rules.py F7의 70)
HOT_TEMP = 30              # 온도 ≥ 30
HUMID = 70                 # 습도 ≥ 70
COLD_TEMP = 15             # 온도 ≤ 15
LOW_CONF = 0.5             # 인식 신뢰도 < 0.5

FOODS = ("banana", "apple", "orange", "broccoli", "carrot")
PLACES = ("statue", "spot2", "spot3")   # 등록된 교내 방문 지점 (rules.PLACE_KO와 같음)

# 입력값 정상 범위 (벗어나면 '알 수 없음'으로 본다)
RANGE_0_100 = (0, 100)      # 포만감·행복도·체력·친밀도·습도·성격 수치
RANGE_CONF = (0.0, 1.0)     # 인식 신뢰도
RANGE_TEMP = (-40, 85)      # 온도(℃): 온습도 센서가 낼 수 있는 범위
MAX_WALK_MINUTES = 24 * 60  # 산책 교내 시간(분) 상한
MAX_HP_GAIN = 40            # 산책 회복량 상한 (기획안 2.3)


def full_threshold(appetite, liked):
    """음식별 배부름 기준 = 60 + 식탐 × 0.5 (좋아하는 음식이면 +10). rules.py와 같은 식."""
    return 60 + appetite * 0.5 + (10 if liked else 0)


def walk_hp_gain(campus_minutes, places, energy):
    """산책 회복량 (기획안 2.3, rules.walk_hp_gain과 같은 식). 정산은 엔진이 하고, 여기서는 일치 여부 확인에만 쓴다."""
    raw = campus_minutes + 5 * len(places) + (10 if "statue" in places else 0)
    return max(0, min(MAX_HP_GAIN, raw, 100 - energy))


def check_same_as_rules(rules):
    """rules.py 모듈을 받아 기준값이 같은지 확인. 다르면 AssertionError."""
    names = ["HUNGRY_BELOW", "TIRED_BELOW", "SULKY_BELOW", "HIGH_TRAIT", "WAKE_TO_EAT_APPETITE",
             "HOT_TEMP", "HUMID", "COLD_TEMP", "LOW_CONF"]
    for n in names:
        assert globals()[n] == getattr(rules, n), f"thresholds.{n}={globals()[n]} ≠ rules.{n}={getattr(rules, n)}"
    assert tuple(rules.FOODS) == FOODS
    assert set(rules.PLACE_KO) == set(PLACES)
    for m in (0, 7, 25, 60):
        for pl in ([], ["spot2"], ["statue", "spot3"]):
            for e in (0, 70, 100):
                assert walk_hp_gain(m, pl, e) == rules.walk_hp_gain(m, pl, e)
    for a in range(0, 101):
        for liked in (True, False):
            assert full_threshold(a, liked) == rules.full_threshold(a, liked)
    # F7 '식탐 < 70'은 rules.py 안에 숫자로 쓰여 있어 경계값으로 확인
    base = {"event": "food_seen", "vision": {"food": "banana", "conf": 0.9, "person": True},
            "env": {"temp": 35, "humidity": 50},
            "pet": {"traits": {"appetite": 69, "active": 50, "grumpy": 50}, "likes": [], "dislikes": [],
                    "satiety": 0, "sleeping": False}}
    assert rules.decide(base)[0] == "F7"
    base["pet"]["traits"]["appetite"] = HEAT_REFUSE_APPETITE
    assert rules.decide(base)[0] == "F9"
