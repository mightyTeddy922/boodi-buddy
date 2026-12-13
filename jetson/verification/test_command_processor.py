"""실물·모델 없이 웹 명령 접수의 트랜잭션과 알림 경계를 검증한다."""

import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import Mock, patch

from jetson import game_data
from jetson.ai_bridge import AIEventBridge
from jetson.command_processor import CommandProcessor

SQL = Path(__file__).resolve().parents[2] / "docs/specifications"


def initialize(path: Path, seed: str) -> None:
    with closing(sqlite3.connect(path)) as db:
        for name in ("ddl.sql", seed):
            db.executescript((SQL / name).read_text(encoding="utf-8"))


class CommandProcessorTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "test.db"
        initialize(self.path, "seed-dev.sql")
        self.notified: list[str] = []
        self.processor = CommandProcessor(self.path, self.notified.append)

    def test_only_direct_feed_messages_require_camera(self) -> None:
        for text in ("밥주기", "밥 주기", "밥 먹자!", " 밥 줄게~ ", "밥 줘", "밥줄께"):
            with self.subTest(text=text):
                self.assertEqual(self.processor.submit("camera-offline", text)[0], 503)
        self.assertEqual(self.notified, [])
        for number, text in enumerate(("밥 먹었어?", "밥 주지 마", "밥주기 설명해 줘", "밥 먹자고 했어")):
            self.assertEqual(self.processor.submit(f"plain-{number}", text)[0], 202)

    def execute(self, sql: str, parameters: tuple = ()) -> list[sqlite3.Row]:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            return db.execute(sql, parameters).fetchall()

    def test_notification_observes_committed_row_in_both_environments(self) -> None:
        for seed in ("seed-dev.sql", "seed-prod.sql"):
            path = self.path.with_name(seed + ".db")
            initialize(path, seed)
            observed: list[sqlite3.Row] = []

            def notify(event_id: str) -> None:
                with closing(sqlite3.connect(path)) as db:
                    db.row_factory = sqlite3.Row
                    observed.extend(db.execute(
                        """SELECT e.* FROM game_events AS e JOIN active_pet AS a ON a.pet_id = e.pet_id
                           WHERE e.event_id = ? AND a.selection_id = 1;""", (event_id,),
                    ))

            processor = CommandProcessor(path, notify)
            self.assertEqual(processor.submit("req_1", "  재워줘\n"), (202, {"request_id": "req_1"}))
            self.assertEqual(len(observed), 1)
            row = observed[0]
            self.assertEqual(row["request_id"], "req_1")
            self.assertEqual(row["event_type"], "user_command")
            self.assertEqual(json.loads(row["input_json"]), {"text": "재워줘"})
            self.assertEqual(row["execution_status"], "pending")
            self.assertIsNone(row["report_text"])
            self.assertIsNone(row["function_name"])

    def test_invalid_inputs(self) -> None:
        for identifier, text in (("bad id", "안녕"), ("가", "안녕"), (123, "안녕"), ("a" * 65, "안녕"),
                                 ("ok", "\ud800"), ("ok", " \n"), ("ok", "가" * 501), ("ok", [])):
            self.assertEqual(self.processor.submit(identifier, text)[0], 400)
        self.assertFalse(self.notified)
        self.assertEqual(self.processor.submit("x" * 64, "가" * 500)[0], 202)

    def test_duplicate_after_execution_and_conflict(self) -> None:
        self.processor.submit("req", "기분 어때?")
        for status in ("pending", "processing", "success", "failed", "unknown"):
            self.execute("UPDATE game_events SET execution_status = ? WHERE request_id = 'req';", (status,))
            self.assertEqual(self.processor.submit("req", " 기분 어때? ")[0], 202)
            self.assertEqual(self.processor.submit("req", "다른 요청")[0], 409)
        self.execute("UPDATE game_events SET delete_yn = 'Y' WHERE request_id = 'req';")
        self.assertEqual(self.processor.submit("req", "기분 어때?")[0], 409)
        self.assertEqual(len(self.notified), 1)

    def test_existing_bridge_failure_matches_poll_and_is_not_requeued(self) -> None:
        # 이전 버전이 저장한 최종 행과 발행 인자를 만든다. pending 행에 run_event를 호출하지 않는다.
        runtime = Mock(version="exp01")
        runtime.ask.side_effect = RuntimeError("offline")
        publish, send = Mock(), Mock()
        bridge = AIEventBridge(self.path, runtime)
        bridge.run_event("old-event", "user_command", send, user="놀자", request_id="old", publish=publish)
        with patch.object(game_data, "DATABASE", self.path.as_uri() + "?mode=ro"):
            code, result = game_data.read_game_data("/chat/old")
        self.assertEqual(code, 200)
        self.assertEqual(result["execution_status"], "failed")
        publish.assert_called_once_with("boodi/chat/out", result)
        self.assertEqual(self.processor.submit("old", "놀자")[0], 202)
        runtime.ask.assert_called_once()
        send.assert_not_called()
        self.assertFalse(self.notified)

    def test_changed_or_missing_active_pet(self) -> None:
        self.processor.submit("req", "깨워줘")
        self.execute("UPDATE active_pet SET pet_id = (SELECT MAX(pet_id) FROM pets);")
        self.assertEqual(self.processor.submit("req", "깨워줘")[0], 409)
        self.execute("UPDATE active_pet SET delete_yn = 'Y';")
        self.assertEqual(self.processor.submit("new", "깨워줘")[0], 503)
        self.assertEqual(len(self.notified), 1)
        self.assertFalse(self.execute("SELECT 1 FROM game_events WHERE request_id = 'new';"))

    def race(self, identifiers: list[str]) -> list[int]:
        barrier = Barrier(len(identifiers), timeout=5)

        def submit(identifier: str) -> int:
            processor = CommandProcessor(self.path, self.notified.append)
            barrier.wait()
            return processor.submit(identifier, "안녕")[0]

        with ThreadPoolExecutor(max_workers=len(identifiers)) as pool:
            return sorted(pool.map(submit, identifiers))

    def test_concurrent_duplicate_notifies_once(self) -> None:
        self.assertEqual(self.race(["same"] * 6), [202] * 6)
        self.assertEqual(len(self.notified), 1)
        self.assertEqual(len(self.execute("SELECT 1 FROM game_events WHERE request_id = 'same';")), 1)

    def test_last_slot_and_duplicate_at_capacity(self) -> None:
        for index in range(19):
            self.assertEqual(self.processor.submit(str(index), "안녕")[0], 202)
        self.assertEqual(self.race(["a", "b"]), [202, 503])
        self.assertEqual(self.processor.submit("0", "안녕")[0], 202)
        self.assertEqual(self.processor.submit("0", "새 요청")[0], 409)
        self.assertEqual(len(self.notified), 20)
        self.assertEqual(len(self.execute("SELECT 1 FROM game_events WHERE execution_status = 'pending';")), 20)
        self.execute("UPDATE game_events SET execution_status = 'processing' WHERE request_id = '0';")
        self.assertEqual(self.processor.submit("extra", "안녕")[0], 202)
        self.execute("UPDATE game_events SET delete_yn = 'Y' WHERE request_id = '1';")
        self.assertEqual(self.processor.submit("extra2", "안녕")[0], 202)

    def test_failed_insert_rolls_back_without_notification(self) -> None:
        self.execute("""CREATE TRIGGER fail AFTER INSERT ON game_events
                        BEGIN SELECT RAISE(FAIL, 'test'); END;""")
        self.assertEqual(self.processor.submit("fail", "안녕")[0], 503)
        self.assertFalse(self.execute("SELECT 1 FROM game_events WHERE request_id = 'fail';"))
        missing = self.path.with_name("missing.db")
        self.assertEqual(CommandProcessor(missing, self.notified.append).submit("fail", "안녕")[0], 503)
        self.assertFalse(missing.exists())
        self.assertFalse(self.notified)

    def test_lost_notification_keeps_accepted_id_without_resubmission(self) -> None:
        notify = Mock(side_effect=RuntimeError("sensitive"))
        processor = CommandProcessor(self.path, notify)
        with self.assertLogs("jetson.command_processor", level="INFO") as logs:
            self.assertEqual(processor.submit("lost", "비공개 입력")[0], 202)
            self.assertEqual(processor.submit("lost", "비공개 입력")[0], 202)
        row = self.execute("SELECT * FROM game_events WHERE request_id = 'lost';")[0]
        self.assertEqual(row["execution_status"], "pending")
        notify.assert_called_once_with(row["event_id"])
        for record in logs.records:
            self.assertEqual(json.loads(record.getMessage())["request_id"], "lost")
            self.assertNotIn("비공개 입력", record.getMessage())
            self.assertNotIn("sensitive", record.getMessage())


if __name__ == "__main__":
    unittest.main()
