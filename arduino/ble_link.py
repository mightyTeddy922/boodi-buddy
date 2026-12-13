"""게임 GATT 서버를 표준 MicroPython bluetooth API에 연결한다."""

from binascii import unhexlify
from protocol import STATE, decode_command

SERVICE = "f3d23000-92bc-45d8-a923-045ddf66a91a"
EVENT = "f3d23001-92bc-45d8-a923-045ddf66a91a"
COMMAND = "f3d23002-92bc-45d8-a923-045ddf66a91a"
WALK = "f3d23003-92bc-45d8-a923-045ddf66a91a"

_CENTRAL_CONNECT = 1
_CENTRAL_DISCONNECT = 2
_GATTS_WRITE = 3
_ENCRYPTION_UPDATE = 28
_GET_SECRET = 29
_SET_SECRET = 30
_PASSKEY_ACTION = 31

_NOTIFY = 0x0010
_WRITE = 0x0008
_PROTECTED_WRITE = _WRITE | 0x1000 | 0x2000


class BleLink:
    """사전 등록된 장치가 암호화·인증·본딩을 만족했을 때만 게임을 전달한다."""

    can_disconnect = True

    def __init__(self, bluetooth, policy, advertising_us, demo=False):
        if type(advertising_us) is not int or advertising_us <= 0:
            raise ValueError("BLE 광고 간격을 설정하세요.")
        self._radio = bluetooth.BLE()
        self._policy = policy
        self._demo = demo
        self._demo_ready = False
        self._advertising_us = advertising_us
        uuid_bytes = unhexlify(SERVICE.replace("-", ""))
        little_endian_uuid = bytes(uuid_bytes[index] for index in range(len(uuid_bytes) - 1, -1, -1))
        self._advert = b"\x02\x01\x06\x09\x09BOODI-12\x11\x07" + little_endian_uuid
        self._handle = None
        self._serial = 0
        self._session = None
        self._command = None
        self._advertise_pending = True
        self._radio.active(True)
        try:
            if not demo:
                self._radio.config(bond=True, mitm=True, le_secure=True)
            spec = (bluetooth.UUID(SERVICE), (
                (bluetooth.UUID(EVENT), _NOTIFY),
                (bluetooth.UUID(COMMAND), _WRITE if demo else _PROTECTED_WRITE),
                (bluetooth.UUID(WALK), _NOTIFY),
            ))
            ((self._event, self._write, self._walk),) = self._radio.gatts_register_services((spec,))
            self._radio.gatts_set_buffer(self._write, 20, False)
            self._radio.irq(self._on_irq)
        except Exception:
            self._radio.active(False)
            raise

    @property
    def session(self):
        if self._advertise_pending:
            self._advertise_pending = False
            try:
                self._radio.gap_advertise(self._advertising_us, adv_data=self._advert)
            except OSError:
                self._advertise_pending = True
        return self._session

    def _close_session(self):
        self._session = None
        self._command = None
        self._demo_ready = False

    def _open_session(self):
        self._serial += 1
        self._session = self._serial

    def _on_irq(self, event, data):
        if event == _CENTRAL_CONNECT:
            handle, address_type, address = data
            if self._handle is not None or (
                not self._demo and not self._policy.registered_peer(address_type, bytes(address))
            ):
                self._radio.gap_disconnect(handle)
                if self._handle is None:
                    self._advertise_pending = True
                return
            self._handle = handle
            self._close_session()
            if self._demo:
                self._open_session()
        elif event == _CENTRAL_DISCONNECT:
            if data[0] == self._handle:
                self._close_session()
                self._handle = None
                self._advertise_pending = True
        elif event == _ENCRYPTION_UPDATE:
            handle, encrypted, authenticated, bonded, _ = data
            if handle == self._handle and not self._demo:
                if encrypted and authenticated and bonded:
                    if self._session is None:
                        self._open_session()
                else:
                    self._close_session()
        elif event == _GATTS_WRITE:
            handle, attribute = data
            if handle == self._handle and attribute == self._write and self._session is not None:
                if self._command is None:
                    self._command = self._radio.gatts_read(self._write)
                else:
                    self._close_session()
                    self._radio.gap_disconnect(handle)
        elif event == _GET_SECRET:
            return None if self._demo else self._policy.get_secret(*data)
        elif event == _SET_SECRET:
            return False  # 운영 루프에서는 페어링 정보를 등록하거나 변경하지 않는다.
        elif event == _PASSKEY_ACTION:
            self._radio.gap_disconnect(data[0])
        return None

    def read_command(self, session):
        if session is None or session != self._session:
            return None
        if not self._demo and not self._subscribed(session, self._event):
            return None
        packet, self._command = self._command, None
        if self._demo and not self._demo_ready and packet is not None:
            _, command = decode_command(packet)
            if command is None or command[0] != STATE:
                return None
            self._demo_ready = True
        return packet

    def _subscribed(self, session, handle):
        return (session is not None and session == self._session and
                (self._demo_ready if self._demo else self._policy.subscribed(self._handle, handle)))

    def walk_ready(self, session):
        return self._subscribed(session, self._walk)

    def _send(self, session, handle, packet):
        if not self._subscribed(session, handle) or not 1 <= len(packet) <= 20:
            return False
        try:
            if self._demo:
                self._radio.gatts_write(handle, packet, True)
            else:
                self._radio.gatts_notify(self._handle, handle, packet)
        except OSError:
            return False
        return True

    def send_event(self, session, packet):
        return self._send(session, self._event, packet)

    def send_walk(self, session, packet):
        return self._send(session, self._walk, packet)

    def disconnect(self, session):
        if session is None or session != self._session:
            return False
        if not self._radio.gap_disconnect(self._handle):
            self._handle = None
            self._advertise_pending = True
        self._close_session()
        return True
