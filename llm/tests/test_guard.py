"""guard.py 자체 테스트.

    python3 llm/tests/test_guard.py

주의: 정답 데이터와 guard가 같은 rules.py를 쓰므로, 이 테스트는 LLM의 일반화 성능이 아니라
'규칙 구현과 보정 동작이 의도대로인지'(시스템 안정성)를 확인한다.

1. 정답 그대로 넣기: Dataset v3 Final 1,500건의 정답 함수·대사를 넣으면 하나도 바뀌지 않아야 한다
   (exp01 입력, exp03 입력(hint 포함) 둘 다).
2. 오류 주입: 잘못된 함수, 잘못된 인자, 호출 누락, 불필요한 호출, 중복 호출, 잘못된 음식, 수면 상태 위반,
   복합 조건 우선순위 위반, 입력값 누락, 대사·동작 불일치 → 기대한 대로 고치거나 막아야 한다.
3. 비정상 입력 (null·문자열 객체, 미등록 지점, 회복량 불일치 등): 예외 없이 상태 변경 없는 fallback.
4. 대체 대사 전수: 모든 행에서 고른 대사가 실제 상황·수치·함수와 어긋나지 않는지 (U5는 수치로 생성).
5. 대사 규칙: 수치 바뀜, 재우기+놀자, 먹지 않는데 '먹을게', 웹 명령 보정 시 원래 대사 미사용, 자는 중 서버 오류.
6. runtime: 서버 모델이 설정과 다르면 실행하지 않음.
7. 실행 ACK: 깨우기·함수 실행 실패 시 성공 대사 미출력, 깨우기 실패 시 뒤 명령 중단, None 입력,
   상태 질문 수치 누락, 소수 수치('11.9점'), 남는 함수 호출 종료 태그.
"""
import copy
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
LLM = os.path.dirname(HERE)
sys.path.insert(0, LLM)
from guard import Guard, FALLBACK_REACT  # noqa: E402


def load(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def gold(r):
    a = r["messages"][2]
    calls = [{"name": c["function"]["name"], "arguments": c["function"]["arguments"]} for c in (a.get("tool_calls") or [])]
    return calls, (a.get("content") or "").strip()


def test_gold(g, rows, label):
    changed = Counter()
    examples = []
    for r in rows:
        x = json.loads(r["messages"][1]["content"])
        calls, text = gold(r)
        rec = g.check(x, calls, text)
        ok = rec["executed_call"] == (calls[0] if calls else None) and rec["executed_text"] == text \
            and rec["validation_status"] in ("accepted", "no_call")
        if not ok:
            changed[r["rule"]] += 1
            if len(examples) < 5:
                examples.append((r["id"], r["rule"], rec["validation_status"], rec["correction_reason"], text, rec["executed_text"]))
    print(f"[정답 그대로·{label}] {len(rows)}건 중 바뀐 것 {sum(changed.values())}건 {dict(changed)}")
    for e in examples:
        print("   ", e)
    return sum(changed.values())


def inject(g, rows):
    """오류 주입 케이스 → (이름, 통과 여부, 상세)"""
    by_rule = {}
    for r in rows:
        by_rule.setdefault(r["rule"], r)
    res = []

    def run(name, r, calls, text, expect_call, expect_status, mutate=None, expect_text_ok=True, llm_error=None):
        x = json.loads(r["messages"][1]["content"])
        if mutate:
            mutate(x)
        rec = g.check(x, calls, text, llm_error=llm_error)
        ok = rec["executed_call"] == expect_call and rec["validation_status"] == expect_status
        if expect_text_ok and rec["executed_text"]:
            ok = ok and not g.text_problems(x, rec["executed_call"], rec["executed_text"], rec["expected_rule"])
        res.append((name, ok, rec["validation_status"], rec["correction_reason"], rec["executed_call"], rec["executed_text"]))

    R = lambda e, l, p, s: {"name": "react", "arguments": {"emotion": e, "led": l, "pattern": p, "sound": s}}
    f8 = by_rule["F8"]; gc, gt = gold(f8)
    food = gc[0]["arguments"]["food"]
    run("잘못된 함수 (F8인데 거절)", f8, [R("refuse", "red", "fast", "refuse")], "싫어!", gc[0], "corrected")
    f5 = by_rule["F5"]; c5, _ = gold(f5)
    run("잘못된 인자 (F5 LED 틀림)", f5, [R("refuse", "green", "fast", "refuse")], gold(f5)[1], c5[0], "corrected")
    t2 = by_rule["T2"]; c2, t2t = gold(t2)
    run("호출 누락 (T2)", t2, [], t2t, c2[0], "corrected")
    t5 = by_rule["T5"]
    run("불필요한 호출 (T5에 react)", t5, [R("happy", "green", "slow", "happy")], "좋아!", None, "corrected")
    run("중복 호출 (F8에 feed 두 번)", f8, gc + gc, gt, gc[0], "corrected")
    other = next(f for f in ("banana", "apple", "orange", "broccoli", "carrot") if f != food)
    run("잘못된 음식 (feed 음식이 인식과 다름)", f8, [{"name": "feed", "arguments": {"food": other}}], gt, gc[0], "corrected")
    f4 = by_rule["F4"]
    run("신뢰도 부족인데 먹기 (F4)", f4, [{"name": "feed", "arguments": {"food": json.loads(f4["messages"][1]["content"])["vision"]["food"] or "apple"}}],
        "잘 먹을게!", None, "corrected")
    f1 = by_rule["F1"]
    run("자는 중·식탐 낮음인데 먹기 (F1)", f1, [{"name": "feed", "arguments": {"food": "apple"}}], "냠냠", None, "corrected",
        mutate=lambda x: x["vision"].update(food="apple", conf=0.9))
    u2 = by_rule["U2"]
    run("수면 위반: 자는데 또 재우기 (U2)", u2, [{"name": "set_sleep", "arguments": {"on": True}}], "잘게~", None, "corrected")
    u4 = by_rule["U4"]
    run("수면 위반: 깨어 있는데 깨우기 (U4)", u4, [{"name": "set_sleep", "arguments": {"on": False}}], "일어났어!", None, "corrected")
    u8 = by_rule["U8"]
    run("수면 위반: 자는데 놀기 (U8)", u8, [R("play", "purple", "fast", "happy")], "놀자!", None, "corrected")
    u7 = by_rule["U7"]
    run("체력 부족인데 놀기 (U7)", u7, [R("play", "purple", "fast", "happy")], "놀자!", gold(u7)[0][0], "corrected")
    run("웹 명령으로 feed (카메라 없음)", by_rule["U10"], [{"name": "feed", "arguments": {"food": "apple"}}], "먹을게", None, "corrected")

    # 복합 조건 우선순위: 정기 점검에서 배고픔+피곤함 → set_sleep이 아니라 배고픔 반응
    t3 = by_rule["T3"]
    run("우선순위 위반 (배고픔+피곤함인데 재우기)", t3, [{"name": "set_sleep", "arguments": {"on": True}}], "잘게…",
        R("hungry", "red", "slow", "none"), "corrected", mutate=lambda x: x["pet"].update(satiety=10, energy=10))
    # 입력 누락
    run("입력 누락 (온도 없음)", by_rule["E3"], [R("refuse", "yellow", "slow", "warn")], "더워", None, "fallback",
        mutate=lambda x: x["env"].pop("temp"))
    run("입력 오류 (포만감 150)", f8, gc, gt, None, "fallback", mutate=lambda x: x["pet"].update(satiety=150))
    run("미등록 음식 (pizza)", f8, [{"name": "feed", "arguments": {"food": "apple"}}], "먹을게", None, "fallback",
        mutate=lambda x: x["vision"].update(food="pizza"))
    # 대사·동작 불일치 (함수는 맞음)
    run("대사 불일치 (먹는데 '안 먹을래')", f8, gc, "안 먹을래.", gc[0], "corrected")
    other_tail = {"boogi": "냥!", "nyangi": "부기~", "sangjji": "냥!"}
    char = json.loads(f8["messages"][1]["content"])["pet"]["character"]
    run("대사 불일치 (다른 캐릭터 어미)", f8, gc, "맛있겠다 " + other_tail[char], gc[0], "corrected")
    u5 = by_rule["U5"]
    run("대사 불일치 (상태 수치 틀림)", u5, gold(u5)[0], "포만감은 1점, 행복도는 2점, 체력은 3점이야.", gold(u5)[0][0], "corrected")
    run("형식 오류 (없는 함수 이름) → 상태 변경 없음", by_rule["U9"], [{"name": "dance", "arguments": {}}], "춤춰!", None, "fallback",
        expect_text_ok=False)
    run("서버 오류 (규칙 이벤트는 규칙대로)", t2, [], "", c2[0], "fallback", llm_error="timeout")
    run("서버 오류 (웹 명령은 아무것도 안 함)", by_rule["U9"], [], "", None, "fallback", llm_error="timeout")
    return res


def test_abnormal_inputs(g, rows):
    """비정상 입력: 예외 없이 상태 변경 없는 fallback이어야 한다 (hints.prepare_input도 예외 없음)."""
    from hints import prepare_input
    by = {}
    for r in rows:
        by.setdefault(r["rule"], r)
    F = lambda: json.loads(by["F8"]["messages"][1]["content"])
    Tk = lambda: json.loads(by["T2"]["messages"][1]["content"])
    W = lambda: json.loads(by["W1"]["messages"][1]["content"])
    U = lambda: json.loads(by["U6"]["messages"][1]["content"])
    def m(f, fn):
        x = f(); fn(x); return x
    cases = [
        ("음식 인식 + env.humidity null", m(F, lambda x: x["env"].update(humidity=None))),
        ("정기 점검 + env null", m(Tk, lambda x: x.update(env=None))),
        ("정기 점검 + env 문자열", m(Tk, lambda x: x.update(env="hot"))),
        ("음식 인식 + vision 문자열", m(F, lambda x: x.update(vision="banana"))),
        ("음식 인식 + vision null", m(F, lambda x: x.update(vision=None))),
        ("pet null", m(F, lambda x: x.update(pet=None))),
        ("traits 문자열", m(F, lambda x: x["pet"].update(traits="glutton"))),
        ("sleeping 문자열", m(Tk, lambda x: x["pet"].update(sleeping="yes"))),
        ("산책 + 미등록 지점", m(W, lambda x: x["walk"].update(places=["statue", "library"]))),
        ("산책 + 회복량이 계산값과 다름", m(W, lambda x: x["walk"].update(hp_gain=(x["walk"]["hp_gain"] % 40) + 1))),
        ("산책 + walk 문자열", m(W, lambda x: x.update(walk="done"))),
        ("웹 명령 + pet.energy 문자열 'abc'", m(U, lambda x: x["pet"].update(energy="abc"))),
    ]
    res = []
    for name, x in cases:
        try:
            prepare_input(x)
            rec = g.check(x, [{"name": "feed", "arguments": {"food": "banana"}}], "먹을게!")
            ok = rec["validation_status"] == "fallback" and rec["executed_call"] is None and rec["executed_text"] == ""
            res.append((name, ok, rec["correction_reason"]))
        except Exception as e:
            res.append((name, False, f"예외 {type(e).__name__}: {e}"))
    # 입력이 객체가 아님
    rec = g.check("not a dict", [], "")
    res.append(("상황 JSON이 문자열", rec["validation_status"] == "fallback" and rec["executed_call"] is None, rec["correction_reason"]))
    rec = g.check(F(), "feed", None)
    res.append(("calls가 목록이 아님 (규칙대로 보정)", rec["validation_status"] == "corrected", rec["correction_reason"]))
    print(f"\n[비정상 입력] {sum(ok for _, ok, _ in res)}/{len(res)} 통과")
    for name, ok, why in res:
        print(f"  {'✅' if ok else '❌'} {name}: {why}")
    return all(ok for _, ok, _ in res)


def test_fallback_lines(g, rows):
    """대체 대사 전수 검사: 모든 행에서 규칙 대사를 골라 실제 상황·수치·함수와 어긋나지 않는지."""
    bad, empty = [], Counter()
    for r in rows:
        if r["rule"] in ("T1", "T5"):
            continue
        x = json.loads(r["messages"][1]["content"])
        calls, _ = gold(r)
        line = g.pick_line(r["rule"], x, r["id"])
        if not line:
            empty[r["rule"]] += 1
            continue
        probs = g.text_problems(x, calls[0] if calls else None, line, r["rule"] if x["event"] != "user_command" else None)
        if probs:
            bad.append((r["id"], r["rule"], probs, line))
    print(f"\n[대체 대사 전수] {len(rows)}건 중 상황과 어긋난 대사 {len(bad)}건, 고를 대사가 없어 무응답 {sum(empty.values())}건 {dict(empty)}")
    for b in bad[:5]:
        print("   ", b)
    for i in ("d1231", "d1266"):
        r = next((r for r in rows if r["id"] == i), None)
        if r:
            x = json.loads(r["messages"][1]["content"])
            print(f"   {i} (U5) 포만{x['pet']['satiety']} 행복{x['pet']['happiness']} 체력{x['pet']['energy']} {x['env']['temp']}℃ 습도{x['env']['humidity']} → {g.pick_line('U5', x, i)}")
    return not bad


def test_text_rules(g, rows):
    """수치·모순·웹 명령 대사 처리."""
    by = {}
    for r in rows:
        by.setdefault(r["rule"], r)
    res = []
    def run(name, rule, calls, text, cond):
        r = by[rule]; x = json.loads(r["messages"][1]["content"])
        rec = g.check(x, calls, text)
        res.append((name, cond(rec, x), rec["validation_status"], rec["correction_reason"], rec["executed_text"]))
    u5 = by["U5"]; px = json.loads(u5["messages"][1]["content"])["pet"]
    sw = f"포만감은 {px['energy']}점, 행복도는 {px['happiness']}점, 체력은 {px['satiety']}점이야."
    if px["energy"] != px["satiety"]:
        run("상태 수치 서로 바뀜 (포만감↔체력)", "U5", [{"name": "get_status", "arguments": {}}], sw,
            lambda rec, x: rec["validation_status"] == "corrected" and "wrong_numbers" in str(rec["correction_reason"]))
    run("재우기 + '신나게 놀자!'", "U1", [{"name": "set_sleep", "arguments": {"on": True}}], "신나게 놀자!",
        lambda rec, x: rec["validation_status"] == "corrected" and rec["executed_text"] != "신나게 놀자!")
    run("F4 호출 없음 + '맛있게 먹을게!'", "F4", [], "맛있게 먹을게!",
        lambda rec, x: rec["validation_status"] == "corrected" and "맛있게 먹을게" not in rec["executed_text"])
    run("웹 명령 인자 보정 시 원래 대사 안 씀", "U6", [{"name": "react", "arguments": {"emotion": "play", "led": "red", "pattern": "fast", "sound": "happy"}}],
        "원래 대사", lambda rec, x: rec["validation_status"] == "corrected" and rec["executed_text"] != "원래 대사")
    run("웹 명령 호출 제거 시 원래 대사 안 씀", "U9", [{"name": "react", "arguments": {"emotion": "hungry", "led": "red", "pattern": "slow", "sound": "none"}}],
        "원래 대사", lambda rec, x: rec["executed_call"] is None and rec["executed_text"] != "원래 대사")
    run("자는 중 웹 명령 + 서버 오류 → idle 반응 없음", "U8", [], "",
        lambda rec, x: True)
    r = by["U8"]; x = json.loads(r["messages"][1]["content"])
    rec = g.check(x, [], "", llm_error="timeout")
    res[-1] = ("자는 중 웹 명령 + 서버 오류 → idle 반응 없음", rec["executed_call"] is None and x["pet"]["sleeping"], rec["validation_status"], rec["correction_reason"], rec["executed_text"])
    print(f"\n[대사·수치·웹 명령] {sum(ok for _, ok, *_ in res)}/{len(res)} 통과")
    for name, ok, st, why, txt in res:
        print(f"  {'✅' if ok else '❌'} {name}: {st} {why} | {txt}")
    return all(ok for _, ok, *_ in res)


def test_runtime():
    """서버 모델이 설정과 다르면 ask()가 실행하지 않고 오류를 낸다."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from runtime import LLMRuntime

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers()
            self.wfile.write(json.dumps({"data": [{"id": "some-other-model"}]}).encode())

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    rt = LLMRuntime("exp01", url=f"http://127.0.0.1:{srv.server_address[1]}")
    try:
        rt.ask({"event_id": "e1", "event": "tick"})
        ok = False
    except RuntimeError as e:
        ok = "설정과 다름" in str(e)
    srv.shutdown()
    print(f"\n[runtime] 서버 모델 불일치 시 실행 중단: {'✅' if ok else '❌'}")
    return ok


def test_final_round(g, rows):
    """마지막 보완: 실행 ACK와 대사, None 입력, 상태 질문 값 누락, 소수 수치, 남는 종료 태그."""
    from hints import prepare_input
    from runtime import LLMRuntime, execute, parse_response
    res = []
    add = lambda name, ok, info="": res.append((name, bool(ok), info))
    X = lambda r: json.loads(r["messages"][1]["content"])

    # P0. 실행 ACK — 자는 중 음식 인식(깨우고 먹기 / 깨우기만) 사례를 정답 데이터에서 찾는다
    wake_call = wake_only = plain = None
    for r in rows:
        x = X(r); calls, text = gold(r)
        rec = g.check(x, calls, text)
        if rec["wake_before"] and rec["executed_call"] and not wake_call:
            wake_call = rec
        elif rec["wake_before"] and not rec["executed_call"] and not wake_only:
            wake_only = rec
        elif not rec["wake_before"] and rec["executed_call"] and rec["executed_text"] and not plain:
            plain = rec
    import copy
    sent = []
    def mk(ok_wake=True, ok_call=True, boom=False):
        def w():
            sent.append("wake")
            if boom:
                raise TimeoutError("ACK 없음")
            return ok_wake
        def c(call):
            sent.append("call"); return ok_call
        return w, c
    add("guard 기록: 깨우기+함수는 실행 예정 2개, pending", wake_call and wake_call["planned_actions"] == ["wake", "call"] and wake_call["execution_status"] == "pending")
    add("guard 기록: 함수 없이 깨우기만 해도 pending", wake_only is not None and wake_only["planned_actions"] == ["wake"] and wake_only["execution_status"] == "pending",
        "정답 데이터에 해당 사례 없음" if wake_only is None else "")
    r1 = copy.deepcopy(wake_call); sent.clear(); t = execute(r1, *mk(ok_wake=False))
    add("깨우기 실패 → 함수 안 보냄, 대사 없음", t == "" and sent == ["wake"] and r1["execution_results"] == {"wake": "failed", "call": "skipped"} and r1["execution_status"] == "failed")
    r2 = copy.deepcopy(wake_call); sent.clear(); t = execute(r2, *mk(ok_call=False))
    add("깨우기 성공·함수 실패 → 대사 없음", t == "" and sent == ["wake", "call"] and r2["execution_results"] == {"wake": "acked", "call": "failed"})
    r3 = copy.deepcopy(wake_call); sent.clear(); t = execute(r3, *mk())
    add("모두 성공 → 대사 출력", t == r3["executed_text"] and t and r3["execution_status"] == "acked" and r3["output_text"] == t)
    if wake_only:
        r4 = copy.deepcopy(wake_only); sent.clear(); t = execute(r4, *mk(ok_wake=False))
        add("함수 없이 깨우기만 → 실패하면 대사 없음", t == "" and r4["execution_status"] == "failed" and r4["execution_results"]["wake"] == "failed")
    r5 = copy.deepcopy(plain); sent.clear(); t = execute(r5, *mk(ok_call=False))
    add("함수 실행 실패 → 성공 대사 출력 안 함", t == "" and r5["output_text"] == "" and r5["executed_text"])
    r6 = copy.deepcopy(wake_call); sent.clear(); t = execute(r6, *mk(boom=True))
    add("ACK 대기 중 예외 → 실패로 기록", t == "" and r6["execution_results"]["wake"] == "failed" and "TimeoutError" in r6.get("execution_error", ""))
    u2 = next(r for r in rows if r["rule"] == "U2")
    r7 = g.check(X(u2), [], gold(u2)[1]); sent.clear(); t = execute(r7, *mk())
    add("실행할 것 없음 → 대사만 출력, 상태 none", t == r7["executed_text"] and sent == [] and r7["execution_status"] == "none")

    # P1. None 입력
    for name, fn in [("prepare_input(None)", lambda: prepare_input(None)),
                     ("build_request(None)", lambda: LLMRuntime("exp03").build_request(None)),
                     ("ask(None) (서버에 보내지 않음)", lambda: LLMRuntime("exp03").ask(None)),
                     ("guard.check(None)", lambda: g.check(None, [], ""))]:
        try:
            out = fn()
            if isinstance(out, dict):
                add(name, out["validation_status"] == "fallback" and out["executed_call"] is None and out["execution_status"] == "none", out["correction_reason"])
            else:
                add(name, True, out[-1] if isinstance(out, tuple) else "")
        except Exception as e:
            add(name, False, f"예외 {type(e).__name__}: {e}")

    # P1. 상태 질문인데 수치 값이 없음
    u5 = next(r for r in rows if r["rule"] == "U5")
    for k, v in [("satiety", None), ("happiness", "abc"), ("energy", "삭제")]:
        x = X(u5)
        if v == "삭제":
            x["pet"].pop(k)
        else:
            x["pet"][k] = v
        rec = g.check(x, [{"name": "get_status", "arguments": {}}], "괜찮아")
        add(f"get_status + pet.{k}={v} → 실행 안 함", rec["validation_status"] == "fallback" and rec["executed_call"] is None and rec["executed_text"] == "", rec["correction_reason"])

    # P2. 소수 수치
    x = X(u5); p = x["pet"]
    t = f"포만감은 {p['satiety']}.9점, 행복도는 {p['happiness']}점, 체력은 {p['energy']}점이야."
    rec = g.check(x, [{"name": "get_status", "arguments": {}}], t)
    add(f"상태 수치 '{p['satiety']}.9점' (실제 {p['satiety']}) → 보정", rec["validation_status"] == "corrected" and "wrong_numbers" in str(rec["correction_reason"]), rec["correction_reason"])
    w = next(r for r in rows if r["rule"] == "W1" and X(r)["walk"]["hp_gain"] > 0)
    x = X(w); calls, text = gold(w); hp = x["walk"]["hp_gain"]
    rec = g.check(x, calls, text.replace(f"{hp}점", f"{hp}.5점"))
    add(f"산책 회복량 '{hp}.5점' (실제 {hp}) → 보정", rec["validation_status"] == "corrected", rec["correction_reason"])

    # P2. 함수 호출 태그
    P = lambda c, tc=None: parse_response({"choices": [{"message": {"content": c, "tool_calls": tc}, "finish_reason": "stop"}]})
    st = '{"name": "get_status", "arguments": {}}'
    for name, out in [("종료 태그만 출력", P("</tool_call>")),
                      ("대사 + 종료 태그만", P("좋아</tool_call>")),
                      ("정상 호출 뒤 종료 태그 하나 더", P(f"<tool_call>{st}</tool_call></tool_call>")),
                      ("서버가 분리한 호출 + 대사에 종료 태그", P("좋아</tool_call>", [{"function": {"name": "get_status", "arguments": "{}"}}]))]:
        add(f"{name} → 파싱 오류", out[2] == "stray_tool_tag" and "tool_call" not in out[1], out)
    add("정상 호출은 오류 아님", P(f"<tool_call>{st}</tool_call>\n좋아")[2] is None)
    t2 = next(r for r in rows if r["rule"] == "T2")
    calls, text = gold(t2)
    rec = g.check(X(t2), calls, text, llm_error="stray_tool_tag")
    add("규칙 이벤트 + 남는 태그 → 규칙대로 실행, fallback 기록", rec["validation_status"] == "fallback" and rec["executed_call"] == (calls[0] if calls else None))

    print(f"\n[실행 ACK·None 입력·수치·태그] {sum(ok for _, ok, _ in res)}/{len(res)} 통과")
    for name, ok, info in res:
        print(f"  {'✅' if ok else '❌'} {name}" + (f": {info}" if info and not ok else ""))
    return all(ok for _, ok, _ in res)


def main():
    g = Guard("test")
    base = load(os.path.join(LLM, "data", "dataset.jsonl"))
    hint = load(os.path.join(LLM, "data_hint", "dataset.jsonl"))
    n1 = test_gold(g, base, "exp01 입력")
    n2 = test_gold(g, hint, "exp03 입력")
    res = inject(g, load(os.path.join(LLM, "data", "val.jsonl")))
    ok_abn = test_abnormal_inputs(g, base)
    ok_lines = test_fallback_lines(g, base)
    ok_text = test_text_rules(g, base)
    ok_rt = test_runtime()
    ok_final = test_final_round(g, base)
    print(f"\n[오류 주입] {sum(ok for _, ok, *_ in res)}/{len(res)} 통과")
    for name, ok, st, why, call, txt in res:
        print(f"  {'✅' if ok else '❌'} {name}: {st} {why} → {call and call['name']}{call and call['arguments'] or ''} | {txt}")
    assert n1 == 0 and n2 == 0 and all(ok for _, ok, *_ in res) and ok_abn and ok_lines and ok_text and ok_rt and ok_final, "실패한 항목이 있음"
    print("\n✅ 모든 자체 테스트 통과 (규칙 구현·보정 동작 확인이며 LLM 일반화 성능 평가는 아님)")


if __name__ == "__main__":
    main()
