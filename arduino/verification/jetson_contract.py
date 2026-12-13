"""게임기 루프와 Jetson 런타임을 가상 전송으로 연결한다."""

import asyncio
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from firmware_smoke import make_firmware
from jetson.game_data import read_game_data
from jetson.runtime_session import GameSession
from jetson.runtime_store import CommandIds, RuntimeStore


class FirmwareJetsonTests(unittest.IsolatedAsyncioTestCase):
    async def test_output_and_walk_end_to_end(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / "verify.db"
            sql = Path(__file__).resolve().parents[2] / "docs" / "specifications"
            with closing(sqlite3.connect(database)) as db, db:
                db.executescript((sql / "ddl.sql").read_text())
                db.executescript((sql / "seed-prod.sql").read_text())
                db.execute("INSERT INTO campus_places (place_id, name, latitude, longitude, radius_m) "
                           "VALUES ('statue', '검증 지점', 0, 0, 1)")
            game, animation, _, _ = make_firmware()
            store = RuntimeStore(database)
            link = game.link
            link.session, link.subscribed = 1, True
            publications, logs = [], []
            session = GameSession(store, CommandIds(Path(directory) / "cmd-id"), {1: "statue"}, 0.5,
                                  lambda *message: publications.append(message),
                                  lambda event, *args, **data: logs.append((event, data)))

            async def write(packet):
                link.commands.append(packet)

            async def until(condition):
                async def drive():
                    while not condition():
                        game.step(int(monotonic() * 1000))
                        animation.done = True
                        while link.events:
                            session.receive_event(link.events.pop(0))
                        if link.walk:
                            # 같은 요약의 재전송으로 중복 정산이 발생하는지 확인한다.
                            packet = link.walk.pop(0)
                            session.receive_walk(packet)
                            session.receive_walk(packet)
                        await asyncio.sleep(0.002)
                await asyncio.wait_for(drive(), 2)

            ready = asyncio.Event()
            runner = asyncio.create_task(session.run(write, ready.set))
            try:
                await until(ready.is_set)
                self.assertEqual(game.device.state, (1, 30, 50, 50, 0))
                game.inputs.result = (0, False, (245, 550), True)
                await until(lambda: game.device.state[2] == 55)
                self.assertEqual(animation.active, [6])
                self.assertIn(("boodi/sensor/env", {"temp": 24.5, "humidity": 55.0}), publications)
                game.inputs.result = (-1, True, None, False)
                await until(lambda: game.device.state[4] == 1)
                self.assertEqual(store.state().sleeping, 1)
                game.inputs.result = (0, True, None, False)
                await until(lambda: game.device.state[4] == 0)
                self.assertEqual(store.state().sleeping, 0)
                game.inputs.result = (0, True, None, False)
                await until(lambda: len(game.display.view[2]) == 4)
                game.inputs.result = (1, True, None, False)
                await until(lambda: game.device.state[0] == 2)
                self.assertEqual(store.state().character_code, "nyangi")
                game.inputs.result = (0, True, None, False)
                await until(lambda: len(game.display.view[2]) == 4)
                game.inputs.result = (0, True, None, False)
                await until(lambda: game.device.state[0] == 1)
                game.inputs.result = (2, True, None, False)
                await until(lambda: game.device.walking)
                game.inputs.result = (0, True, None, False)
                await until(lambda: any(event == "walk_settled" and payload["duplicate"]
                                        for event, payload in logs) and not game.device.awaiting_walk_ack)
                self.assertEqual(game.device.state[3], 67)
                with patch("jetson.game_data.DATABASE", database.as_uri() + "?mode=ro"):
                    code, history = read_game_data("/history")
                self.assertEqual(code, 200)
                self.assertEqual(len(history["walks"]), 1)
                self.assertEqual(history["walks"][0]["hp_gain"], 17)
            finally:
                session.close()
                await asyncio.wait_for(runner, 2)


if __name__ == "__main__":
    unittest.main()
