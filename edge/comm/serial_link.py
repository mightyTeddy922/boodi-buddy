import queue
import threading
import time

from edge.comm.protocol import decode, encode


class SerialLink:
    """한 번에 한 명령만 보내고 ACK를 기다린다. 이벤트는 events 큐에 쌓인다."""

    def __init__(self, port, baud=115200, timeout=0.4, retries=3, serial_obj=None):
        if serial_obj is None:
            import serial
            serial_obj = serial.Serial(port, baud, timeout=0.1)
            time.sleep(2)  # 포트를 열면 Uno가 리셋된다
        self.ser, self.timeout, self.retries = serial_obj, timeout, retries
        self.events, self._acks = queue.Queue(), queue.Queue()
        self._seq, self._lock, self._run = 0, threading.Lock(), True
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        buf = b""
        while self._run:
            try:
                buf += self.ser.read(64)
            except Exception as e:  # 케이블 분리
                if self._run:
                    self.events.put(["LOST", str(e)])
                return
            *lines, buf = buf.split(b"\n")
            for line in lines:
                f = decode(line)
                if f:
                    (self._acks if f[0] == "A" else self.events).put(f)

    def send(self, cmd, *args):
        with self._lock:
            self._seq = self._seq % 255 + 1
            data = encode("C", self._seq, cmd, *args)
            for _ in range(self.retries):
                try:
                    self.ser.write(data)
                except Exception:
                    return False
                end = time.monotonic() + self.timeout
                while (left := end - time.monotonic()) > 0:
                    try:
                        ack = self._acks.get(timeout=left)
                    except queue.Empty:
                        break
                    if len(ack) == 3 and ack[1] == str(self._seq):
                        return ack[2] == "OK"
            return False

    def close(self):
        self._run = False
        self.ser.close()
