"""Guard validate 모드와 실행 결과 보고(report.py) 테스트.

    python3 llm/tests/test_validate_mode.py

validate 모드: LLM 판단이 실행 가능하면 규칙 정답과 달라도 유지하고, 실행할 수 없는 호출만 막는다.
strict 모드(기존)는 같은 입력에서 규칙 정답으로 보정되는지 함께 확인해 두 모드의 차이를 보인다.
"""
import copy
import json
import os
import sys
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from guard import Guard  # noqa: E402
from report import build_facts, check_report, proposed_call, report_request, template  # noqa: E402
from runtime import TOOLS  # noqa: E402
from runtime import LLMRuntime  # noqa: E402

PETS = {
    "boogi": {"name": "상상부기", "traits": {"appetite": 80, "active": 30, "grumpy": 20},
              "likes": ["banana"], "dislikes": ["broccoli"]},
    "nyangi": {"name": "한성냥이", "traits": {"appetite": 40, "active": 60, "grumpy": 80},
               "likes": ["apple"], "dislikes": ["carrot"]},
}


def situation(event="food_seen", char="boogi", food="banana", conf=0.9, satiety=20, energy=50,
              sleeping=False, temp=24, humidity=55, user=None):
    p = PETS[char]
    return {"event_id": "t", "event": event,
            "vision": {"food": food, "conf": conf if food else 0.0, "person": True} if event == "food_seen"
            else {"food": None, "conf": 0.0, "person": None},
            "env": {"temp": temp, "humidity": humidity}, "shake": event == "shake", "walk": None,
            "pet": {"pet_id": 1, "name": p["name"], "character": char, "adult": None, "traits": dict(p["traits"]),
                    "likes": list(p["likes"]), "dislikes": list(p["dislikes"]), "satiety": satiety,
                    "happiness": 50, "energy": energy, "intimacy": None, "sleeping": sleeping},
            "user": user}


def react(e, led, pat, snd):
    return {"name": "react", "arguments": {"emotion": e, "led": led, "pattern": pat, "sound": snd}}


def feed(food):
    return {"name": "feed", "arguments": {"food": food}}


class ValidateModeTests(unittest.TestCase):
    def setUp(self):
        self.v = Guard("exp03", mode="validate")
        self.s = Guard("exp03", mode="strict")

    def both(self, x, calls, text="", **kw):
        return self.v.check(copy.deepcopy(x), calls, text, **kw), self.s.check(copy.deepcopy(x), calls, text, **kw)

    def test_mode_name_checked(self):
        with self.assertRaises(ValueError):
            Guard("exp03", mode="loose")

    def test_tick_hunger_report_matches_state_in_both_rounds(self):
        x = situation(event="tick", satiety=29)
        call = react("hungry", "red", "slow", "none")
        facts = {"event": "tick", "execution_status": "success", "executed_function": "react",
                 "arguments": call["arguments"], "satiety_after": 29, "energy": 50, "character": "boogi"}
        for text in ("배가 꽉 찼거든. 나중에 줘 부기.", "배가 곱아서 힘들어 부기…"):
            rec = self.v.check(x, [call], text)
            self.assertEqual(rec["executed_call"], call)
            self.assertNotEqual(rec["executed_text"], text)
            self.assertTrue(check_report(text, facts))
        self.assertFalse(check_report("배고파. 밥 좀 줘 부기!", facts))
        self.assertTrue(check_report("배고파서 힘들어 부기.", dict(facts, satiety_after=59)))

    def test_tick_cannot_put_a_hungry_pet_to_sleep(self):
        sleep = {"name": "set_sleep", "arguments": {"on": True}}
        rec = self.v.check(situation(event="tick", satiety=29), [sleep], "잘게 부기.")
        self.assertIn("tick_sleep_not_tired", rec["correction_reason"])
        self.assertEqual(rec["executed_call"], react("hungry", "red", "slow", "none"))
        rec = self.v.check(situation(event="tick", satiety=60, energy=19), [sleep], "잘게 부기.")
        self.assertEqual(rec["executed_call"], sleep)

    def test_liked_food_cannot_exceed_capacity(self):
        runtime = LLMRuntime("exp03", guard_mode="validate")
        for value in (99, 100):
            x = situation(satiety=value)
            _, sent, _ = runtime.build_request(x)
            self.assertEqual(sent["hint"]["full_for_food"], value == 100)
            result = self.v.check(x, [feed("banana")], "바나나 냠냠 부기!")
            if value == 100:
                self.assertIn("feed_blocked:F6", result["correction_reason"])
                self.assertEqual(result["executed_call"], react("refuse", "green", "slow", "refuse"))
            else:
                self.assertEqual(result["executed_call"], feed("banana"))

    @patch("requests.get")
    def test_new_weights_require_matching_model_id(self, get):
        runtime = LLMRuntime("exp03", model_id="next.gguf")
        get.return_value.json.return_value = {"data": [{"id": "boodi-exp03"}]}
        with self.assertRaises(RuntimeError):
            runtime.ensure_server()
        get.return_value.json.return_value = {"data": [{"id": "next.gguf"}]}
        runtime.ensure_server()
        self.assertEqual(runtime.guard.model_version, "next.gguf")
        self.assertIn("hint", runtime.build_request(situation())[1])

    def test_sleep_cannot_announce_wake(self):
        call = {"name": "set_sleep", "arguments": {"on": True}}
        facts = {"execution_status": "success", "executed_function": "set_sleep", "arguments": call["arguments"]}
        for text in ("잘 자. 일어날게 부기!", "지금 일어났어 부기!"):
            result = self.v.check(situation(event="user_command", user="재워줘"), [call], text)
            self.assertEqual(result["executed_call"], call)
            self.assertNotEqual(result["executed_text"], text)
            self.assertIn("woke_but_slept", check_report(text, facts))
        self.assertIn("woke_but_slept", check_report("잘 잤다! 오늘도 힘내자 부기~", facts))
        self.assertFalse(check_report("자고 내일 일어날게 부기!", facts))

    def test_wake_cannot_claim_the_pet_is_still_asleep(self):
        call = {"name": "set_sleep", "arguments": {"on": False}}
        facts = {"execution_status": "success", "executed_function": "set_sleep", "arguments": call["arguments"]}
        x = situation(event="user_command", user="깨워줘", sleeping=True)
        for text in ("자는데 왜 아직 깨어 있는데? 부기…", "아직 자고 있어 부기."):
            result = self.v.check(x, [call], text)
            self.assertEqual(result["executed_call"], call)
            self.assertNotEqual(result["executed_text"], text)
            self.assertIn("slept_but_woke", check_report(text, facts))
        for text in ("으음… 깼어. 안녕 부기~", "자는데 왜 깨웠어 부기."):
            self.assertFalse(check_report(text, facts))

    def test_shake_of_awake_pet_cannot_claim_it_woke_up(self):
        call = react("happy", "green", "slow", "happy")
        text = "히히, 쌓는 줄 알고 깼어. 부기~"
        result = self.v.check(situation(event="shake"), [call], text)
        self.assertNotEqual(result["executed_text"], text)
        facts = {"execution_status": "success", "executed_function": "react", "sleeping_before": False}
        self.assertIn("woke_but_already_awake", check_report(text, facts))
        self.assertFalse(check_report("흔들흔들 기분 좋다 부기~", facts))
        self.assertFalse(check_report("잠에서 깼어 부기!", dict(facts, sleeping_before=True, woke_up_first=True)))

    def test_hungry_liked_refusal_is_kept(self):
        call = react("refuse", "green", "slow", "refuse")
        v, s = self.both(situation(), [call], "지금은 안 먹을래 부기.")
        self.assertEqual(v["executed_call"], call)
        self.assertEqual(v["validation_status"], "accepted")
        self.assertIn("rule_mismatch_allowed", v["correction_reason"])
        self.assertEqual(v["executed_text"], "지금은 안 먹을래 부기.")
        self.assertEqual(s["executed_call"], feed("banana"))          # strict는 규칙 정답으로 바꿈

    def test_normal_feed_accepted(self):
        v, _ = self.both(situation(), [feed("banana")], "바나나 맛있겠다 부기!")
        self.assertEqual((v["executed_call"], v["validation_status"]), (feed("banana"), "accepted"))
        self.assertEqual(v["correction_reason"], [])

    def test_wrong_food_blocked_not_replaced(self):
        v, s = self.both(situation(food="apple"), [feed("banana")], "바나나 냠냠 부기!")
        self.assertIsNone(v["executed_call"])                          # 실행 차단 (사과로 바꾸지 않음)
        self.assertIn("feed_food_mismatch", v["correction_reason"])
        self.assertEqual(s["executed_call"], feed("apple"))

    def test_full_feed_becomes_refusal(self):
        x = situation(char="nyangi", food="apple", satiety=95)
        v, _ = self.both(x, [feed("apple")], "사과 잘 먹을게 냥!")
        self.assertEqual(v["executed_call"]["arguments"]["emotion"], "refuse")
        self.assertIn("feed_blocked:F6", v["correction_reason"])
        self.assertEqual(v["validation_status"], "corrected")

    def test_disliked_and_hot_feed_blocked(self):
        for x, rule in ((situation(food="broccoli"), "F5"), (situation(char="nyangi", food="banana", temp=33), "F7")):
            v = self.v.check(x, [feed(x["vision"]["food"])], "")
            self.assertEqual(v["executed_call"]["name"], "react")
            self.assertIn(f"feed_blocked:{rule}", v["correction_reason"])

    def test_no_food_and_low_conf_feed_blocked(self):
        for x, why in ((situation(food=None), "feed_no_confirmed_food"),
                       (situation(food="multiple"), "feed_no_confirmed_food"),
                       (situation(conf=0.3), "feed_low_conf")):
            v = self.v.check(x, [feed("banana")], "")
            self.assertIsNone(v["executed_call"], why)
            self.assertIn(why, v["correction_reason"])

    def test_env_color_choice_kept(self):
        call = react("happy", "purple", "fast", "none")
        v, s = self.both(situation(event="env_change"), [call], "기분 좋아 부기!")
        self.assertEqual(v["executed_call"], call)
        self.assertNotEqual(s["executed_call"], call)

    def test_server_error_does_nothing(self):
        v, s = self.both(situation(), [], "", llm_error="server_error:Timeout")
        self.assertIsNone(v["executed_call"])
        self.assertTrue(v.get("llm_failed"))
        self.assertEqual(v["validation_status"], "fallback")
        self.assertEqual(s["executed_call"], feed("banana"))          # strict는 규칙이 대신 판단

    def test_unknown_function_blocked(self):
        v = self.v.check(situation(), [{"name": "dance", "arguments": {}}], "")
        self.assertIsNone(v["executed_call"])
        self.assertEqual(v["validation_status"], "fallback")

    def test_malformed_call_list_does_nothing(self):
        v = self.v.check(situation(), "feed", None)
        self.assertIsNone(v["executed_call"])
        self.assertEqual(v["validation_status"], "fallback")

    def test_low_appetite_sleeping_pet_stays_asleep(self):
        x = situation(char="nyangi", food="apple", sleeping=True)
        v = self.v.check(x, [react("refuse", "red", "fast", "refuse")], "")
        self.assertIsNone(v["executed_call"])
        self.assertFalse(v["wake_before"])
        self.assertIn("asleep_low_appetite", v["correction_reason"])

    def test_wake_only_when_acting(self):
        x = situation(sleeping=True)
        fed = self.v.check(copy.deepcopy(x), [feed("banana")], "바나나 냠냠 부기!")
        self.assertTrue(fed["wake_before"])
        self.assertEqual(fed["planned_actions"], ["wake", "call"])
        silent = self.v.check(copy.deepcopy(x), [], "")
        self.assertFalse(silent["wake_before"])
        self.assertEqual(silent["planned_actions"], [])

    def test_env_react_while_asleep_blocked(self):
        v = self.v.check(situation(event="env_change", sleeping=True, temp=33),
                         [react("refuse", "yellow", "slow", "warn")], "")
        self.assertIsNone(v["executed_call"])
        self.assertIn("react_while_asleep", v["correction_reason"])

    def test_contradicting_text_dropped_but_call_kept(self):
        call = react("refuse", "green", "slow", "refuse")
        v = self.v.check(situation(), [call], "바나나 잘 먹을게 부기!")
        self.assertEqual(v["executed_call"], call)
        self.assertEqual(v["executed_text"], "")
        self.assertTrue(any(r.startswith("text_mismatch") for r in v["correction_reason"]))

    def test_user_play_custom_led_kept(self):
        call = react("play", "yellow", "slow", "happy")
        v, s = self.both(situation(event="user_command", user="놀자!"), [call], "같이 놀자 부기!")
        self.assertEqual(v["executed_call"], call)
        self.assertEqual(s["executed_call"]["arguments"]["led"], "purple")

    def test_user_play_when_tired_still_refused(self):
        v = self.v.check(situation(event="user_command", energy=10, user="놀자!"),
                         [react("play", "yellow", "slow", "happy")], "")
        self.assertEqual(v["executed_call"]["arguments"]["emotion"], "refuse")


class ReportTests(unittest.TestCase):
    def facts(self, call=None, **over):
        x = situation()
        rec = {"executed_call": call or feed("banana"), "execution_results": {"wake": None, "call": "acked"},
               "predicted_call": [call or feed("banana")], "expected_rule": "F8", "correction_reason": []}
        after = {"satiety": 40, "happiness": 50, "energy": 50, "sleeping": 0}
        f = build_facts(x, rec, {"satiety": 20, "happiness": 50, "energy": 50, "sleeping": 0}, after, "success")
        f.update(over)
        return f

    def test_facts_are_actual_values(self):
        f = self.facts()
        self.assertEqual((f["satiety_before"], f["satiety_after"], f["satiety_gain"]), (20, 40, 20))
        self.assertEqual((f["executed_function"], f["food_ko"], f["tail"], f["reason"]), ("feed", "바나나", "부기", "좋아하는 음식이라서"))
        self.assertTrue(f["liked_food"])

    def test_templates_always_pass_check(self):
        cases = [self.facts(),
                 self.facts(call=react("refuse", "green", "slow", "refuse")),
                 self.facts(call={"name": "set_sleep", "arguments": {"on": True}}, event="user_command"),
                 self.facts(call={"name": "set_sleep", "arguments": {"on": False}}, event="user_command"),
                 self.facts(call=react("happy", "green", "slow", "happy"), event="env_change")]
        for f in cases:
            t = template(f)
            self.assertTrue(t)
            self.assertEqual(check_report(t, f), [], t)

    def test_check_catches_errors(self):
        f = self.facts()
        self.assertIn("wrong_numbers", check_report("바나나 먹었어 부기! 포만감 90!", f))
        self.assertIn("unconfirmed_food_values", check_report("40점 높아졌어 부기!", f))
        self.assertIn("unconfirmed_food_values", check_report("포만감은 가마다 부기~", f))
        self.assertIn("other_character_tail", check_report("바나나 맛있다 냥!", f))
        self.assertIn("invalid_language", check_report("먹는 건 荣幸이야 부기.", f))
        self.assertIn("missing_character_tail", check_report("바나나 먹었어.", f))
        self.assertIn("refuses_but_ate", check_report("바나나 안 먹을래 부기.", f))
        self.assertIn("wrong_food", check_report("사과 맛있다 부기!", f))
        self.assertIn("format", check_report('<tool_call>{"name":"feed"}</tool_call>', f))
        self.assertIn("not_success", check_report("바나나 먹었어 부기!", self.facts(execution_status="unknown")))
        self.assertEqual(check_report("좋아하는 바나나 먹어서 포만감이 20에서 40이 됐어 부기!", f), [])
        refuse = self.facts(call=react("refuse", "green", "slow", "refuse"))
        self.assertIn("ate_but_no_feed", check_report("바나나 먹었어 부기!", refuse))

    def test_request_follows_lecture_message_order(self):
        # 13주차: system → user → assistant(tool_calls) → tool(실행 결과) → 최종 답변 (LLM 2회 호출)
        base = [{"role": "system", "content": "S"}, {"role": "user", "content": "{}"}]
        body = report_request(self.facts(), feed("banana"), base, TOOLS, 80)
        self.assertEqual([m["role"] for m in body["messages"]], ["system", "user", "assistant", "tool"])
        call = body["messages"][2]["tool_calls"][0]
        self.assertEqual((call["function"]["name"], json.loads(call["function"]["arguments"])), ("feed", {"food": "banana"}))
        tool = body["messages"][3]
        self.assertEqual((tool["tool_call_id"], tool["name"]), (call["id"], "feed"))
        self.assertEqual(json.loads(tool["content"])["satiety_after"], 40)
        self.assertEqual(body["tool_choice"], "none")                     # 보고 중 추가 호출 금지
        self.assertNotIn("grammar", LLMRuntime("exp03").build_request(situation())[0])
        self.assertIn("[가-힣]", body["grammar"])
        self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual(body["max_tokens"], 80)

    def test_guard_change_is_reported_not_hidden(self):
        # 모델이 feed(사과)를 요청했는데 배불러서 거절 반응이 실행됨 → assistant에는 모델 요청, tool에는 실제 결과
        rec = {"predicted_call": [feed("apple")], "executed_call": react("refuse", "green", "slow", "refuse"),
               "execution_results": {"wake": None, "call": "acked"}, "expected_rule": "F6",
               "correction_reason": ["feed_blocked:F6"]}
        x = situation(char="nyangi", food="apple", satiety=95)
        pet = {"satiety": 95, "happiness": 50, "energy": 50, "sleeping": 0}
        f = build_facts(x, rec, pet, pet, "success")
        self.assertEqual(proposed_call(rec), feed("apple"))
        self.assertEqual((f["executed_function"], f["model_function"], f["changed_by_guard"]), ("react", "feed", True))
        self.assertEqual(f["guard_note"], "배가 불러서 먹기가 막힘")

    def test_runtime_report_uses_or_rejects_answer(self):
        rt = LLMRuntime("exp03", require_verified=False)

        class Resp:
            def __init__(self, msg, finish="stop"):
                self.j = {"choices": [{"message": msg, "finish_reason": finish}]}
            def raise_for_status(self):
                pass
            def json(self):
                return self.j

        class Session:
            def __init__(self, resp):
                self.resp, self.bodies = resp, []
            def post(self, url, json, timeout):
                self.bodies.append((json, timeout))
                return self.resp

        x = situation()
        good = Session(Resp({"content": "좋아하는 바나나를 먹었부기! 포만감 20에서 40이 됐어 부기!"}))
        text, info = rt.report(self.facts(), x, feed("banana"), session=good)
        self.assertTrue(text)
        body, timeout = good.bodies[0]
        self.assertEqual(timeout, rt.report_timeout)
        first, _, _ = rt.build_request(x)
        self.assertEqual(body["messages"][:2], first["messages"])         # 1차와 같은 system·user
        tool = Session(Resp({"content": "", "tool_calls": [{"function": {"name": "feed", "arguments": "{\"food\":\"banana\"}"}}]}))
        self.assertIsNone(rt.report(self.facts(), x, feed("banana"), session=tool)[0])
        cut = Session(Resp({"content": "바나나를"}, finish="length"))
        self.assertIsNone(rt.report(self.facts(), x, feed("banana"), session=cut)[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
