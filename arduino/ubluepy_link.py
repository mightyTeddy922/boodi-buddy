"""Nano nRF 포트의 ubluepy용 과제 시연 GATT 서버."""

from ble_link import SERVICE, EVENT, COMMAND, WALK
from protocol import STATE, decode_command


class UbluepyDemoLink:
    # Upstream ubluepy Peripheral.disconnect() does not close the connection.
    can_disconnect = False

    def __init__(self, ubluepy):
        self._api = ubluepy
        self._peripheral = ubluepy.Peripheral()
        self._service = ubluepy.Service(ubluepy.UUID(SERVICE))
        characteristic = ubluepy.Characteristic
        self._events = characteristic(ubluepy.UUID(EVENT), props=characteristic.PROP_NOTIFY,
                                      attrs=characteristic.ATTR_CCCD)
        self._commands = characteristic(ubluepy.UUID(COMMAND), props=characteristic.PROP_WRITE)
        self._walk = characteristic(ubluepy.UUID(WALK), props=characteristic.PROP_NOTIFY,
                                     attrs=characteristic.ATTR_CCCD)
        for endpoint in (self._events, self._commands, self._walk):
            self._service.addCharacteristic(endpoint)
        self._peripheral.addService(self._service)
        self._peripheral.setConnectionHandler(self._on_event)
        self._serial = 0
        self._session = None
        self._command = None
        self._ready = False
        self._advertise_pending = True

    def _on_event(self, event, handle, data):
        constants = self._api.constants
        if event == constants.EVT_GAP_CONNECTED:
            self._serial += 1
            self._session = self._serial
            self._command = None
            self._ready = False
        elif event == constants.EVT_GAP_DISCONNECTED:
            self._session = None
            self._command = None
            self._ready = False
            self._advertise_pending = True
        elif event == constants.EVT_GATTS_WRITE and self._session is not None:
            # CCCD writes are two bytes; command is the only other writable attribute.
            if data is not None and 4 <= len(data) <= 20 and self._command is None:
                self._command = bytes(data)

    @property
    def session(self):
        if self._advertise_pending:
            self._advertise_pending = False
            try:
                self._peripheral.advertise(device_name="BOODI-12", services=[self._service])
            except OSError:
                self._advertise_pending = True
        return self._session

    def read_command(self, session):
        if session is None or session != self._session:
            return None
        packet, self._command = self._command, None
        if packet is not None and not self._ready:
            _, command = decode_command(packet)
            if command is None or command[0] != STATE:
                return None
            self._ready = True
        return packet

    def walk_ready(self, session):
        return session is not None and session == self._session and self._ready

    def _send(self, session, characteristic, packet):
        if not self.walk_ready(session) or not 1 <= len(packet) <= 20:
            return False
        try:
            characteristic.write(packet)
        except OSError:
            return False
        return True

    def send_event(self, session, packet):
        return self._send(session, self._events, packet)

    def send_walk(self, session, packet):
        return self._send(session, self._walk, packet)
