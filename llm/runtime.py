"""부디버디 LLM 호출 묶음 (엔진 orchestrator.py가 쓰는 입구).

힌트 생성(hints.py) → llama-server 요청 → 응답 읽기 → 검증·보정(guard.py)을 한 번에 한다.
모델 버전(models.json의 active 또는 직접 지정)에 따라 시스템 프롬프트·힌트 사용 여부가 함께 바뀐다.

    from llm.runtime import LLMRuntime
    llm = LLMRuntime()                          # models.json의 active (기본 exp01)
    llm.ensure_server()                         # 서버 모델이 설정과 다르면 RuntimeError (경고만 하고 넘어가지 않음)
    rec = llm.ask(situation)                    # situation: interface.md 3장 상황 JSON (hint 없이)
    text = execute(rec, send_wake, send_call)   # 깨우기 → 함수 순서로 실행, ACK가 모두 오면 대사, 아니면 ""

- ask()가 돌려주는 것은 '무엇을 실행할지' 결정이다 (executed_call = 실행 예정 함수).
- execute()가 엔진의 BLE 전송 함수(ACK를 기다려 True/False)를 불러 실제로 실행하고 결과를 기록한다.
  깨우기에 실패하면 뒤 명령을 보내지 않고, 실행이 하나라도 실패하면 성공을 뜻하는 대사를 출력하지 않는다.
- 같은 event_id 중복 실행 방지는 엔진의 기존 SQLite 정책을 따른다 (ask를 부르기 전에 엔진이 확인).
  엔진에 그런 확인이 없을 때만 LLMRuntime(dedupe=True)로 메모리 안 중복 방지를 켠다.
"""
import collections
import json
import os
import re
import time

try:
    from .guard import Guard
    from .hints import prepare_input, sanitize
    from .report import check_report, report_request
except ImportError:
    from guard import Guard
    from hints import prepare_input, sanitize
    from report import check_report, report_request

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = json.load(open(os.path.join(HERE, "models.json"), encoding="utf-8"))
TOOLS = json.load(open(os.path.join(HERE, "llm_tools.json"), encoding="utf-8"))


def parse_response(j):
    """llama-server /v1/chat/completions 응답 → (calls, text, error). error는 None 또는 사유 문자열."""
    try:
        ch = j["choices"][0]
        msg = ch["message"]
    except Exception:
        return [], "", "bad_response"
    if not isinstance(msg, dict):
        return [], "", "bad_response"
    err = "truncated" if ch.get("finish_reason") == "length" else None
    calls = []
    for c in msg.get("tool_calls") or []:
        try:
            args = c["function"].get("arguments") or "{}"
            calls.append({"name": c["function"]["name"], "arguments": json.loads(args) if isinstance(args, str) else args})
        except Exception:
            err = err or "bad_tool_json"
    text = msg.get("content") or ""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    if not calls and "<tool_call>" in text:      # 서버가 함수 호출을 분리하지 못한 경우 직접 읽기
        for m in re.finditer(r"<tool_call>\s*(.*?)\s*</tool_call>", text, re.S):
            try:
                o = json.loads(m.group(1))
                a = o.get("arguments", {})
                calls.append({"name": o["name"], "arguments": json.loads(a) if isinstance(a, str) else a})
            except Exception:
                err = err or "bad_tool_json"
        if "<tool_call>" in re.sub(r"<tool_call>.*?</tool_call>", "", text, flags=re.S):
            err = err or "truncated"
        text = re.sub(r"<tool_call>.*?</tool_call>", "", text, flags=re.S).split("<tool_call>")[0]
    if "<tool_call>" in text or "</tool_call>" in text:   # 종료 태그만 있거나 정상 호출 뒤에 태그가 더 붙음
        err = err or "stray_tool_tag"
        text = text.replace("<tool_call>", "").replace("</tool_call>", "")
    return calls, text.strip(), err


def execute(rec, send_wake, send_call):
    """guard 결정(rec)을 실제로 실행하고 결과를 rec에 기록한다. 반환: 실제로 출력할 대사 ("" 이면 출력 안 함).

    send_wake(): 엔진이 A,idle을 보내고 실행 ACK를 기다려 성공 여부(True/False)를 돌려준다.
                 sleeping=false 저장은 ACK가 온 경우에만 한다 (콜백 안 또는 반환 뒤 execution_results를 보고).
    send_call(call): interface 4.3 변환표대로 명령을 보내고 실행 ACK 성공 여부를 돌려준다.
                 포만감 등 상태 변경도 ACK가 온 경우에만 한다.
    순서: 깨우기(wake_before) → 함수(executed_call). 깨우기에 실패하면 함수는 보내지 않는다(skipped).
    실행할 것이 하나라도 실패하면 성공을 뜻하는 대사를 출력하지 않는다. 실행할 것이 없으면 대사만 출력한다.
    콜백이 예외를 내면 실패로 기록한다 (execution_error)."""
    res = rec.setdefault("execution_results", {"wake": None, "call": None})
    plan = rec.get("planned_actions")
    if plan is None:
        plan = (["wake"] if rec.get("wake_before") else []) + (["call"] if rec.get("executed_call") else [])
        rec["planned_actions"] = plan

    def run(step, fn):
        try:
            ok = fn() is True
        except Exception as e:
            rec["execution_error"] = f"{step}:{type(e).__name__}:{e}"
            ok = False
        res[step] = "acked" if ok else "failed"
        return ok

    if "wake" in plan and not run("wake", send_wake):
        if "call" in plan:
            res["call"] = "skipped"
        rec["execution_status"], rec["output_text"] = "failed", ""
        return ""
    if "call" in plan and not run("call", lambda: send_call(rec["executed_call"])):
        rec["execution_status"], rec["output_text"] = "failed", ""
        return ""
    rec["execution_status"] = "acked" if plan else "none"
    rec["output_text"] = rec.get("executed_text") or ""
    return rec["output_text"]


class LLMRuntime:
    def __init__(self, version=None, url="http://127.0.0.1:8081", timeout=30, max_tokens=128,
                 require_verified=True, dedupe=False, guard_mode="strict", report_timeout=8,
                 report_max_tokens=96, model_id=None):
        self.profile = version or CONFIG["active"]
        self.cfg = CONFIG[self.profile]
        # 입력 형식은 유지하고 가중치만 바꿀 때도 실제 모델 ID를 기록하고 검증한다.
        self.version = model_id or self.profile
        self.expected_ids = {model_id} if model_id else {self.cfg["alias"], self.cfg["gguf"]}
        self.system_prompt = open(os.path.join(HERE, self.cfg["system_prompt"]), encoding="utf-8").read().strip()
        self.url, self.timeout, self.max_tokens = url.rstrip("/"), timeout, max_tokens
        self.report_timeout, self.report_max_tokens = report_timeout, report_max_tokens
        self.guard = Guard(self.version, mode=guard_mode)
        self.require_verified, self.verified = require_verified, False
        self.dedupe, self.seen = dedupe, collections.OrderedDict()

    def build_request(self, situation):
        """(요청 body, 실제로 보낸 상황 JSON, 비정상 입력 목록). 객체가 아닌 입력도 예외 없이 처리한다."""
        clean = {k: v for k, v in situation.items() if k != "hint"} if isinstance(situation, dict) else situation
        sent, issues = prepare_input(clean) if self.cfg["use_hints"] else sanitize(clean)
        if self.guard.at_capacity(sent) and sent.get("hint", {}).get("full_for_food") is not None:
            sent["hint"]["full_for_food"] = True
        body = {"messages": [{"role": "system", "content": self.system_prompt},
                             {"role": "user", "content": json.dumps(sent, ensure_ascii=False)}],
                "tools": TOOLS, "temperature": 0, "max_tokens": self.max_tokens}
        return body, sent, issues

    def ask(self, situation, session=None):
        import requests
        if not isinstance(situation, dict):     # 상황 JSON이 아님: 서버에 보내지 않고 아무것도 실행하지 않음
            _, sent, issues = self.build_request(situation)
            return self.guard.check(situation, [], "", input_issues=issues, latency_ms=0)
        if self.require_verified and not self.verified:
            self.ensure_server()
        eid = situation.get("event_id") if isinstance(situation, dict) else None
        if self.dedupe and eid is not None and eid in self.seen:
            return {"event_id": eid, "event": situation.get("event"), "model_version": self.version,
                    "predicted_call": [], "predicted_text": "", "executed_call": None, "executed_text": "",
                    "validation_status": "fallback", "correction_reason": ["duplicate_event"], "expected_rule": None,
                    "input_issues": [], "wake_before": False, "latency_ms": 0, "planned_actions": [],
                    "execution_status": "none", "execution_results": {"wake": None, "call": None}, "output_text": None}
        body, sent, issues = self.build_request(situation)
        t0 = time.time()
        try:
            r = (session or requests).post(f"{self.url}/v1/chat/completions", json=body, timeout=self.timeout)
            r.raise_for_status()
            calls, text, err = parse_response(r.json())
        except Exception as e:
            calls, text, err = [], "", f"server_error:{type(e).__name__}"
        ms = round((time.time() - t0) * 1000)
        rec = self.guard.check(sent, calls, text, input_issues=issues, latency_ms=ms, llm_error=err)
        if self.dedupe and eid is not None:
            self.seen[eid] = True
            while len(self.seen) > 1000:
                self.seen.popitem(last=False)
        return rec

    def report(self, facts, situation, call, session=None):
        """2차 호출: 1차와 같은 [system, user]에 assistant(tool_calls)와 tool(실제 실행 결과)을 붙여
        최종 보고를 받는다 (강의의 '메시지가 오가는 순서'). tool_choice="none"이라 함수를 더 부르지 않는다.

        반환 (text, info). text가 None이면 호출한 쪽에서 검증된 1차 대사 또는 기본 문장을 쓴다.
        이미 실행한 물리 동작은 다시 보내지 않는다.
        """
        import requests
        first, _, _ = self.build_request(situation)
        body = report_request(facts, call, first["messages"], TOOLS, self.report_max_tokens)
        t0 = time.time()
        try:
            r = (session or requests).post(f"{self.url}/v1/chat/completions", json=body, timeout=self.report_timeout)
            r.raise_for_status()
            calls, text, err = parse_response(r.json())
        except Exception as e:
            calls, text, err = [], "", f"server_error:{type(e).__name__}"
        ms = round((time.time() - t0) * 1000)
        problems = ([err] if err else []) + (["tool_call_in_report"] if calls else []) + check_report(text, facts)
        return (None if problems else text), {"latency_ms": ms, "raw_text": text, "problems": problems}

    def verify_server(self):
        """llama-server에 뜬 모델 이름이 설정(alias 또는 gguf 파일명)과 같은지. 반환 (ok, 서버가 알려준 id 목록)."""
        import requests
        try:
            ids = [m.get("id", "") for m in requests.get(f"{self.url}/v1/models", timeout=5).json().get("data", [])]
        except Exception as e:
            return False, [f"서버 응답 없음: {e}"]
        ok = any(isinstance(i, str) and os.path.basename(i) in self.expected_ids for i in ids)
        return ok, ids

    def ensure_server(self):
        """서버 모델이 설정과 같지 않으면 RuntimeError. 같으면 이후 ask()가 바로 요청한다."""
        ok, ids = self.verify_server()
        if not ok:
            raise RuntimeError(f"llama-server 모델이 설정과 다름: 서버 {ids}, 기대 {sorted(self.expected_ids)} "
                               f"(입력 설정={self.profile}). 모델과 --alias를 확인하세요.")
        self.verified = True
