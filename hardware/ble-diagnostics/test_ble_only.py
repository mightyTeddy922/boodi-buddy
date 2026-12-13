"""The Jetson diagnostic path must work without a serial port."""
import struct
import unittest
from contextlib import AsyncExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import all_devices as bench


class BLEOnlyTest(unittest.IsolatedAsyncioTestCase):
    async def test_missing_board_stops(self):
        with patch('bleak.BleakScanner.discover', new_callable=AsyncMock, return_value={}) as scan, \
                patch('builtins.print'), patch('builtins.input') as prompt, \
                patch('subprocess.run') as run:
            self.assertEqual(await bench.main(dht_only=True), 1)
            self.assertEqual(scan.await_count, 2)
            prompt.assert_not_called()
            run.assert_not_called()

    async def test_notify_then_write(self):
        device = SimpleNamespace(name='BOODI-12')
        advertisement = SimpleNamespace(local_name='BOODI-12', service_uuids=[bench.SERVICE])
        client = AsyncMock()
        client.services = Mock()
        client.__aenter__.return_value = client
        frame = struct.pack('<4B8h', 1, 0xd3, 0x60, 1, 248, 320, 0, 0, 1000, 500, 537, 1000)

        async def subscribe(uuid, callback):
            self.assertEqual(uuid, bench.EVENT)
            callback(None, frame)
            callback(None, b'DONE')

        client.start_notify.side_effect = subscribe
        with patch('bleak.BleakScanner.discover', new_callable=AsyncMock,
                   return_value={'device': (device, advertisement)}), \
                patch('bleak.BleakClient', return_value=client), patch('builtins.print'):
            async with AsyncExitStack() as stack:
                read, send = await bench.bluetooth(stack)
                await bench.execute(read, send, b'PASV')
                client.write_gatt_char.assert_awaited_once_with(bench.COMMAND, b'PASV', response=True)

    def test_game_spec_examples(self):
        self.assertEqual(struct.pack('<HBhH', 1, 1, 240, 600),
                         bytes.fromhex('01 00 01 F0 00 58 02'))
        self.assertEqual(struct.pack('<IBBBB', 17, 1, 3, 1, 1),
                         bytes.fromhex('11 00 00 00 01 03 01 01'))
        self.assertEqual(struct.pack('<HBIB', 2, 4, 17, 0),
                         bytes.fromhex('02 00 04 11 00 00 00 00'))
