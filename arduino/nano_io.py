"""보드 프로필에 연결할 Nano 입력 및 출력 드라이버."""

from struct import unpack


class DhtReading:
    """보드에서 초기화한 MicroPython DHT11 읽기를 ENV 단위로 바꾼다."""

    def __init__(self, sensor):
        self.sensor = sensor

    def __call__(self):
        self.sensor.measure()
        return round(self.sensor.temperature() * 10), round(self.sensor.humidity() * 10)


class LSM9DS1:
    """LSM9DS1을 장착한 Nano 33 BLE의 가속도 채널만 사용한다."""

    def __init__(self, bus, sleep_ms, address=0x6b):
        self.bus, self.address = bus, address
        if self._read(0x0f, 1) != b"\x68":
            raise OSError("LSM9DS1 장치 ID가 일치하지 않습니다.")
        self.bus.writeto_mem(self.address, 0x22, b"\x05")  # 소프트 리셋
        sleep_ms(10)
        if self._read(0x0f, 1) != b"\x68":
            raise OSError("LSM9DS1 리셋 응답을 확인할 수 없습니다.")
        self.bus.writeto_mem(self.address, 0x22, b"\x44")  # BDU와 다중 바이트 주소 증가
        self.bus.writeto_mem(self.address, 0x1f, b"\x38")  # XYZ 가속도 축 활성화
        self.bus.writeto_mem(self.address, 0x20, b"\x70")  # 119 Hz, ±4g

    def _read(self, register, length):
        data = self.bus.readfrom_mem(self.address, register, length)
        if len(data) != length:
            raise OSError("LSM9DS1 응답 길이가 올바르지 않습니다.")
        return data

    def __call__(self):
        if not self._read(0x17, 1)[0] & 1:
            return None
        return tuple(value * (4.0 / 32768) for value in unpack("<hhh", self._read(0x28, 6)))


class CommonAnodeLed:
    """공통 양극 RGB LED는 선택 색상만 LOW로 켠다."""

    def __init__(self, red, green, blue):
        self.red, self.green, self.blue = red, green, blue
        self(0)

    def __call__(self, code):
        if type(code) is not int or code not in (0, 1, 2):
            raise ValueError("정의되지 않은 LED 코드입니다.")
        self.red(1)
        self.green(1)
        self.blue(1)
        if code == 1:
            self.green(0)
        elif code == 2:
            self.red(0)


class PassiveTone:
    """이미 설정한 PWM 핀에서 수동 부저를 구동한다."""

    def __init__(self, pwm):
        self.pwm = pwm
        self.pwm.duty_u16(0)

    def __call__(self, hz):
        self.pwm.duty_u16(0)
        if hz:
            self.pwm.freq(hz)
            self.pwm.duty_u16(32768)


class NanoIO:
    """확인한 MicroPython 핀 식별자로 배선표의 장치를 연결한다."""

    def __init__(self, machine, dht, pins, spi, uart, acceleration, pwm_factory, axis_name):
        if axis_name not in ("A0", "A1"):
            raise ValueError("보정한 조이스틱 축을 지정하세요.")
        self.spi, self.uart, self.acceleration = spi, uart, acceleration
        pin = machine.Pin
        required = {"D2", "D3", "D5", "D6", "D7", "D8", "D9", "D10", "A3", axis_name}
        if not required <= set(pins) or len({pins[name] for name in required}) != len(required):
            raise ValueError("배선표의 핀마다 고유한 MicroPython 핀 식별자가 필요합니다.")
        self.cs = pin(pins["D10"], pin.OUT, value=1)
        self.dc = pin(pins["D9"], pin.OUT, value=1)
        self.reset = pin(pins["D8"], pin.OUT, value=1)
        confirm = pin(pins["D5"], pin.IN, pin.PULL_UP)
        self.button = lambda: confirm.value() == 0
        self.axis = machine.ADC(pin(pins[axis_name])).read_u16
        self.dht = DhtReading(dht.DHT11(pin(pins["D2"])))
        self.led = CommonAnodeLed(*(pin(pins[name], pin.OUT, value=1) for name in ("D6", "D7", "A3")))
        self.tone = PassiveTone(pwm_factory(pin(pins["D3"])))
