"""격리 DB와 가상 ACK로 2차 보고를 확인한다. 실물 전송 없음."""
from unittest.mock import Mock

from jetson.verification.test_report_method_b import Base, FEED, SLEEP_ON, ScriptedRuntime
from llm.report import build_facts, check_report, report_request
from llm.runtime import LLMRuntime, TOOLS


class Exp04Report(Base):
    def pipeline(self, calls, line, reply):
        rt = ScriptedRuntime(calls, line)
        rt.profile = "exp04"
        model = LLMRuntime(version="exp04", require_verified=False)
        http = Mock()
        http.post.return_value.json.return_value = {"choices": [{"message": reply}]}
        rt.report = lambda *a: model.report(*a, session=http)
        return self.bridge(rt, report=True), http

    def test_unknown_and_failed_never_claim_feed(self):
        for eid, state, text in (
            ("lost", "unknown", "응답이 없어서 바나나를 먹었는지 모르겠어 부기."),
            ("no", "failed", "바나나를 먹으려다 실패했어 부기."),
        ):
            bridge, http = self.pipeline([FEED], "잘 먹었어 부기!", {"content": text})
            rec = self.food(bridge, self.sender(state), eid)
            self.assertEqual(self.row(eid)["execution_status"], state)
            self.assertEqual(self.row(eid)["report_text"], text)
            self.assertEqual(rec["report"]["source"], "llm")
            self.assertIsNone(rec["report"]["facts"]["executed_function"])
            self.assertFalse(rec["report"]["facts"]["changed_by_guard"])
            self.assertEqual(self.pet()["satiety"], 30)
            self.assertTrue(self.food(bridge, self.sender(), eid)["duplicate"])
            body = http.post.call_args.kwargs["json"]
            self.assertEqual(body["tool_choice"], "none")
            self.assertEqual([m["role"] for m in body["messages"]], ["system", "user", "assistant", "tool"])
            http.post.assert_called_once()
        self.assertEqual(len(self.sent), 2)

    def test_invalid_report_keeps_system_result(self):
        for i, msg in enumerate((
            {"content": "이제 잠들었어 부기!"},
            {"content": "응답이 없지만 성공했어 부기!"},
            {"content": "잠들려다 실패했어 부기."},
            {"content": "", "tool_calls": [{"function": {"name": "feed", "arguments": "{}"}}]},
        )):
            bridge, _ = self.pipeline([SLEEP_ON], "이제 잘게 부기!", msg)
            rec = self.web(bridge, f"lost{i}", "재워줘", self.sender("unknown"))
            self.assertEqual(rec["report"]["source"], "system")
            self.assertEqual(self.chat_out()[-1]["text"], "기기 실행 결과를 확인하지 못했습니다.")
            self.assertEqual(self.pet()["sleeping"], 0)
        self.assertEqual(len(self.sent), 4)

    def test_lookup_uses_db_without_ack(self):
        pet = self.pet()
        text = f"포만감 {pet['satiety']}점, 행복도 {pet['happiness']}점, 체력 {pet['energy']}점이야 부기."
        call = {"name": "get_status", "arguments": {}}
        bridge, _ = self.pipeline([call], text, {"content": text})
        rec = self.web(bridge, "lookup", "지금 상태 알려줘", self.sender())
        self.assertEqual(rec["report"]["source"], "llm")
        facts = rec["report"]["facts"]
        self.assertIsNone(facts["ack_received"])
        self.assertEqual(self.sent, [])
        self.assertIn("wrong_status", check_report(text.replace("포만감 30", "포만감 31"), facts))
        self.assertIn("0-9", report_request(facts, call, [], TOOLS)["grammar"])

    def test_no_function_and_partial_sync(self):
        bridge, http = self.pipeline([], "안녕 부기~", {})
        self.web(bridge, "hello", "안녕", self.sender())
        http.post.assert_not_called()
        bridge, http = self.pipeline([FEED], "맛있어 부기!", {})
        rec = self.food(bridge, self.sender("success", "unknown"))
        self.assertEqual(rec["db_status"], "unknown")
        self.assertEqual(self.pet()["satiety"], 50)
        self.assertEqual(len(self.sent), 2)
        http.post.assert_not_called()

    def test_same_function_changed_arguments_and_reason(self):
        rec = {"expected_rule": "S6", "predicted_call": [{"name": "react", "arguments": {"emotion": "play"}}],
               "executed_call": {"name": "react", "arguments": {"emotion": "happy"}},
               "execution_results": {"call": "acked"}}
        facts = build_facts({"event": "shake"}, rec, self.pet(), self.pet(), "success")
        self.assertTrue(facts["changed_by_guard"])
        self.assertEqual(facts["reason"], "흔들리는 게 좋아서")
        rec.update(expected_rule="F9", predicted_call=[FEED], executed_call=FEED)
        facts = build_facts({"event": "food_seen"}, rec, self.pet(), self.pet(), "success")
        self.assertEqual(facts["reason"], "아직 먹을 여유가 있어서")
