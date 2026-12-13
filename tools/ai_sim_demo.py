"""저장소 루트에서 실행. 팀 가상 BLE + 임시 DB + 실제 llama-server (또는 명시적 Guard-only)."""
import argparse
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "simulator"))
from arduino.device import AckMode, VirtualArduino
from ble_codec import CommandCode, EventCode, parse_event
from jetson.peer import VirtualJetson
from jetson.ai_bridge import AIEventBridge
from jetson.game import SimulatorGame
from llm.runtime import LLMRuntime
from llm.guard import Guard


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", choices=["exp01", "exp03"], default="exp01")
    p.add_argument("--guard-only", action="store_true", help="실제 모델 대신 의도적으로 빈 출력을 넣어 Guard 검증 (LLM 성능 아님)")
    p.add_argument("--food", choices=["banana","apple","orange","broccoli","carrot","multiple","none"], default="banana")
    p.add_argument("--conf", type=float, default=.9)
    p.add_argument("--temp", type=float, default=24)
    p.add_argument("--humidity", type=float, default=55)
    p.add_argument("--sleeping", action="store_true")
    p.add_argument("--ack", choices=["success","failure","lost"], default="success")
    p.add_argument("--allow-degraded", action="store_true", help="가상 장치에서만 제안된 축소 효과 매핑을 승인")
    args = p.parse_args()
    if args.guard_only:
        class MockRuntime:
            version = args.model
            def ask(self, situation):
                return Guard(self.version).check(situation, [], "")
        runtime = MockRuntime()
        print("주의: Guard-only 모의 실행 (실제 LLM 추론 아님)")
    else:
        runtime = LLMRuntime(version=args.model)
        runtime.ensure_server()
    with TemporaryDirectory() as directory:
        db_path = Path(directory)/"demo.db"
        with closing(sqlite3.connect(db_path)) as db:
            for name in ("ddl.sql","seed-dev.sql"):
                db.executescript((ROOT/"docs/specifications"/name).read_text(encoding="utf-8"))
        game = SimulatorGame(db_path,{1:"statue"})
        if args.sleeping:
            game.set_test_state(30,50,50,1)
        dev, peer = VirtualArduino(), VirtualJetson()
        dev.connected = True
        dev.ack_mode = AckMode(args.ack)
        bridge = AIEventBridge(db_path,runtime,allow_degraded=args.allow_degraded)
        def send(code, values):
            packet = peer.command(CommandCode(int(code)), values)
            result = dev.receive(packet)
            status = "unknown"
            if result.packet is not None:
                _, event, ack = parse_event(result.packet)
                if event == EventCode.EXEC_ACK and ack[0] == peer.last_command.cmd_id:
                    status = "success" if ack[1] == 0 else "failed"
            print("BLE(sim)", packet.hex(" "), status)
            return {"status":status,"cmd_id":peer.last_command.cmd_id}
        rec = bridge.run_event(uuid4().hex,"food_seen",send,environment=(args.temp,args.humidity),
             vision={"food":None if args.food=="none" else args.food,"conf":args.conf,"person":True})
        print(json.dumps(rec,ensure_ascii=False,indent=2))
        print("DB 확정 상태:",game.state())
        print("임시 DB/가상 Arduino만 사용. 실제 장치 테스트 아님.")

if __name__ == "__main__":
    main()
