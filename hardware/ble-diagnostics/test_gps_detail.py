import unittest
from unittest.mock import patch
from gps_detail import Sky


def sentence(body):
    crc = 0
    for byte in body.encode():
        crc ^= byte
    return f'${body}*{crc:02X}'.encode()


def fragments(body, seq):
    raw = sentence(body)
    return [bytes([seq, 0xd4, i//17 | (128 if i+17>=len(raw) else 0)]) + raw[i:i+17]
            for i in range(0, len(raw), 17)]


class GPSTest(unittest.TestCase):
    def setUp(self):
        self.sky = Sky()

    def test_multiple_sentences(self):
        a = 'GPGSV,2,1,05,01,23,112,34,03,24,112,,04,20,110,22,05,78,160,44'
        b = 'GPGSV,2,2,05,09,35,071,27'
        for f in fragments(a,36):
            self.sky.feed(f)
        self.assertIsNone(self.sky.view)
        for f in fragments(b,37):
            self.sky.feed(f)
        self.assertEqual(self.sky.view[1], 5)
        self.assertEqual(self.sky.view[2]['03'], '—')
        self.assertEqual(self.sky.view[2]['09'], '27')

    def test_no_satellites(self):
        self.assertIn('대기', self.sky.report(2)['시야 내 위성'])
        self.sky.feed(sentence('GPGSV,1,1,00'))
        self.sky.feed(sentence('GPGGA,123456,,,,,0,00,99.99,,,,,,'))
        self.assertEqual(self.sky.report(2)['시야 내 위성'], '0개')
        self.assertEqual(self.sky.report(2)['위치 계산에 사용'], '0개')

    def test_coordinates(self):
        self.sky.feed(sentence('GPGGA,120000,3730.000,N,12715.000,E,1,06,0.9,10,M,0,M,,'))
        self.assertEqual(self.sky.report(3)['위도, 경도'], '37.500000, 127.250000')
        self.assertNotIn('위도, 경도', self.sky.report(2))
        self.sky.feed(sentence('GPRMC,123456,V,,,,,,,,,,N'))
        self.assertIsNone(self.sky.position)
        self.sky.feed(sentence('GPRMC,123456,A,1230.0,S,04130.0,W,,,,,,A'))
        self.assertEqual(self.sky.report(3)['위도, 경도'], '-12.500000, -41.500000')
        with patch('gps_detail.time.monotonic', return_value=self.sky.position[0]+11):
            self.assertNotIn('위도, 경도', self.sky.report(3))

    def test_drop_and_corruption(self):
        body = 'GPGGA,120000,3730.000,N,12715.000,E,1,06,0.9,10,M,0,M,,'
        for f in fragments(body,1)[::2]:
            self.sky.feed(f)
        self.sky.feed(sentence(body).replace(b'3730',b'3731'))
        self.assertIsNone(self.sky.position)
