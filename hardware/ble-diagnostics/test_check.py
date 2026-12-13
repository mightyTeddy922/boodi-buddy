import struct
import unittest
from check import decode


class DecodeTest(unittest.TestCase):
    def test_sensors(self):
        line = decode(struct.pack("<4B8h", 10, 209, 31, 33, 245, 560,
                                  -100, 0, 990, 512, 1023, 1210))
        for value in ["24.5°C 56.0%", "-0.10", "1.21g", "X=512 Y=1023",
                      "D5 누름", "순환)=2", "좌표 확정"]:
            self.assertIn(value, line)

    def test_errors(self):
        line = decode(bytes([0, 209, 2, 4]) + bytes(16))
        for value in ["체크섬 오류", "초기화 실패", "좌표 미확정"]:
            self.assertIn(value, line)
        self.assertNotIn("°C", line)

    def test_unknown(self):
        for frame in (bytes(20), b'', b'original'):
            self.assertIn("형식 미확인", decode(frame))


class SummaryTest(unittest.TestCase):
    def test_inputs(self):
        from all_devices import summary
        rows = [(i,209,59,1+16*int(i>0),235,560,x,0,0,x,x,1000)
                for i,x in enumerate([512,20,1000,512])]
        report = summary(rows)
        self.assertIn("양방향 감지", report["조이스틱 Y"])
        self.assertIn("동작 감지", report["IMU"])
        self.assertIn("해제 감지", report["D5 버튼"])
        self.assertEqual(report["GPS 위치"], "좌표 확정")

    def test_no_motion(self):
        from all_devices import summary
        rows = [(0,209,34,2,0,0,0,0,0,512,512,0)]*10
        report = summary(rows)
        self.assertEqual(report["GPS 통신"], "정상")
        self.assertIn("미확정", report["GPS 위치"])
        self.assertIn("재검사", report["조이스틱 X"])
        self.assertIn("재검사", report["D5 버튼"])
        self.assertIn("확인 필요", report["DHT11"])
        self.assertIn("확인 필요", report["IMU"])

    def test_intermittent_dht_no_gps(self):
        from all_devices import summary
        codes = [3]*14 + [4]*4 + [3]*9 + [1]*4 + [3]*4 + [1]*5
        rows = [(i,209,56,c,249,330,20,0,1010,502,538,1020)
                for i,c in enumerate(codes, 15)]
        report = summary(rows)
        for text in ("간헐 오류", "시간 초과", "체크섬 오류", "24.9°C"):
            self.assertIn(text, report["DHT11"])
        self.assertIn("판정 보류", report["GPS 위치"])


class BuzzerTest(unittest.IsolatedAsyncioTestCase):
    async def test_modes(self):
        from all_devices import buzzers, packet
        from unittest.mock import AsyncMock, patch, call
        self.assertFalse(packet(bytes([0,209,32])+bytes(17)))
        self.assertTrue(packet(bytes([0,210,96])+bytes(17)))
        self.assertFalse(packet(bytes([0,210,224])+bytes(17)))
        send = AsyncMock()
        result = {}
        with patch("all_devices.asyncio.to_thread", side_effect=[True, True, False]):
            await buzzers(AsyncMock(return_value=b"DONE"), send, result)
        self.assertEqual(send.await_args_list, [call(b"ACTV"), call(b"PASV")])
        self.assertEqual(result["부저 능동형"], "청취 확인")
        self.assertEqual(result["부저 수동형"], "패턴 미확인")

    async def test_dht_repeated_notifications(self):
        from all_devices import dht_test, packet
        from unittest.mock import AsyncMock, Mock, patch
        self.assertFalse(packet(bytes([0,209,96])+bytes(17)))
        frames = [struct.pack("<4B8h", i,210,96,8*(i%2)+(4 if i==3 else 1),
                              254,310,0,0,0,0,0,0)
                  for i in range(11) for _ in range(4)]
        result = {}
        with patch("builtins.print"):
            await dht_test(AsyncMock(side_effect=frames), None, result)
        self.assertIn("10회 중 9회 성공", result["DHT11"])
        self.assertIn("체크섬 오류", result["DHT11"])
        self.assertIn("25.4°C", decode(frames[4]))

class GPSModeTest(unittest.IsolatedAsyncioTestCase):
    async def test_gps_states(self):
        from all_devices import gps_test
        from unittest.mock import AsyncMock, Mock, patch
        for state, label in enumerate(["수신 없음", "수신 중", "좌표 미확정", "좌표 확정"]):
            result = {}
            frame = bytes([1,210,96 | state]) + bytes(17)
            with patch("builtins.print"):
                with patch("all_devices.time", monotonic=Mock(side_effect=[0,0,31])):
                    await gps_test(AsyncMock(return_value=frame), AsyncMock(), result)
            self.assertIn(label, result["GPS 통신" if state<2 else "GPS 위치"])
