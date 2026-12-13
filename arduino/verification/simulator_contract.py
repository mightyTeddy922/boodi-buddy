"""실물용 코어의 패킷을 기존 Simulator와 양방향으로 대조한다."""

import unittest

from ble_codec import CommandCode, EventCode, parse_event
from device import Device
from jetson.peer import VirtualJetson


class SimulatorContractTests(unittest.TestCase):
    def test_action_and_retransmission(self):
        device = Device()
        peer = VirtualJetson()
        packet = peer.command(CommandCode.ACTION, (3, 1, 1))
        self.assertIsNone(device.receive_command(packet))
        command_id, code, args = device.pending_command
        self.assertEqual((code, args), (CommandCode.ACTION, (3, 1, 1)))
        _, event, fields = parse_event(device.finish_command(command_id, True))
        self.assertEqual((event, fields), (EventCode.EXEC_ACK, (command_id, 0)))
        _, event, fields = parse_event(device.receive_command(peer.resend_command()))
        self.assertEqual((event, fields), (EventCode.EXEC_ACK, (command_id, 0)))
        self.assertIsNone(device.pending_command)

    def test_walk_reconnection_and_ack(self):
        codes = tuple(range(1, 10))
        device = Device(codes)
        peer = VirtualJetson(frozenset(codes))
        session_id = 0x8000000000000001
        device.start_walk(session_id)
        for code in codes:
            device.record_gps(True, 20, code)
        device.finish_walk()
        first, second = device.walk_fragments()
        self.assertIsNone(peer.receive_walk(first))
        peer.disconnect()
        self.assertIsNone(peer.receive_walk(second))
        summary = peer.receive_walk(first)
        self.assertEqual((summary.session_id, summary.minutes, summary.places), (session_id, 3, codes))
        _, event, fields = parse_event(device.receive_command(peer.command(CommandCode.WALK_ACK, (session_id,))))
        self.assertEqual((event, fields), (EventCode.EXEC_ACK, (1, 0)))
        self.assertFalse(device.awaiting_walk_ack)


if __name__ == "__main__":
    unittest.main()
