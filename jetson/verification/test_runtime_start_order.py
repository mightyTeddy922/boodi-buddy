"""런타임 시작 순서 회귀 테스트: 단일 실행 잠금을 얻은 뒤에만 중단된 processing 요청을 복구한다.

실제 BLE·MQTT·LLM 없이 game_runtime.main()의 시작 경로만 확인한다. fcntl을 쓰므로 Linux에서 실행한다.
"""
import fcntl
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "simulator")]
import jetson.ai_bridge
import jetson.game_runtime as game_runtime
import llm.runtime

ENV = {
    "APP_ENV": "test",
    "JETSON_BLE_ADDRESS": "aa:bb:cc:dd:ee:ff",
    "JETSON_BLE_CONNECT_SECONDS": "5",
    "JETSON_BLE_ACK_SECONDS": "2",
    "JETSON_MQTT_HOST": "mosquitto",
    "JETSON_AI_ENABLED": "1",
    "JETSON_VISION_BUDGET_SECONDS": "3",
    "JETSON_LLM_TIMEOUT_SECONDS": "5",
}


class StartOrderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.lock_path = self.directory / "game-runtime.lock"
        self.calls = []
        store = SimpleNamespace(directory=self.directory,
                                state=lambda: SimpleNamespace(mqtt_state=lambda: {}))
        self.bridge = MagicMock(allow_degraded=False)
        self.bridge.recover_interrupted.side_effect = self._recover
        self.run = AsyncMock(side_effect=lambda *a, **k: self.calls.append("run"))
        patches = [
            patch.dict(os.environ, ENV, clear=False),
            patch.object(game_runtime, "RuntimeStore", return_value=store),
            patch.object(game_runtime, "BluezTransport"),
            patch.object(game_runtime, "CommandIds"),
            patch.object(game_runtime, "MqttOutput"),
            patch.object(game_runtime, "start_command_intake", return_value=None),
            patch.object(game_runtime, "run", self.run),
            patch.object(jetson.ai_bridge, "AIEventBridge", return_value=self.bridge),
            patch.object(llm.runtime, "LLMRuntime", return_value=SimpleNamespace(version="exp03")),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _recover(self):
        # 복구 시점에 이미 단일 실행 잠금을 쥐고 있어야 한다: 다른 열린 파일로는 잠글 수 없어야 함.
        with self.lock_path.open("a") as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                self.calls.append("recover_with_lock")
            else:
                fcntl.flock(other, fcntl.LOCK_UN)
                self.calls.append("recover_without_lock")
        return 0

    def test_second_runtime_does_not_recover_existing_processing(self):
        with self.lock_path.open("a") as running:  # 이미 실행 중인 런타임이 잠금을 보유
            fcntl.flock(running, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(SystemExit) as stopped:
                game_runtime.main()
        self.assertEqual(stopped.exception.code, 1)
        self.bridge.recover_interrupted.assert_not_called()
        self.run.assert_not_called()

    def test_recovery_runs_after_lock_and_before_runtime(self):
        game_runtime.main()
        self.assertEqual(self.calls, ["recover_with_lock", "run"])

    def test_ai_disabled_skips_recovery(self):
        with patch.dict(os.environ, {"JETSON_AI_ENABLED": "0"}):
            game_runtime.main()
        self.bridge.recover_interrupted.assert_not_called()
        self.assertEqual(self.calls, ["run"])

    def test_calls_setting_reaches_game_session(self):
        for setting, enabled in (("0", False), ("1", True)):
            with self.subTest(report=setting), patch.dict(os.environ, {"JETSON_AI_REPORT": setting}):
                game_runtime.main()
                self.assertIs(jetson.ai_bridge.AIEventBridge.call_args.kwargs["report"], enabled)


if __name__ == "__main__":
    unittest.main(verbosity=2)
