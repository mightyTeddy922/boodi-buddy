import json
import os
from collections.abc import Mapping
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from threading import Lock
from uuid import uuid4

from paho.mqtt import client as mqtt

TOPICS = {
    "boodi/sensor/env": (0, False),
    "boodi/ai/vision": (0, False),
    "boodi/pet/state": (1, True),
    "boodi/event/walk": (1, False),
    "boodi/chat/out": (1, False),
    "boodi/system/status": (1, True),
}
OFFLINE = {"online": False, "arduino_connected": False}


class MqttOutput:
    def __init__(self, password_file: Path, state: Mapping[str, object], log, *,
                 host: str = "mosquitto", client_prefix: str = "boodi-sim",
                 system: Mapping[str, object] | None = None) -> None:
        self._lock = Lock()
        self._latest = {
            "boodi/system/status": ({"online": True, "arduino_connected": False, "walking": False}
                                    if system is None else system),
            "boodi/pet/state": state,
        }
        self._log = log
        self._connected = False
        self._closed = False
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                   client_id=f"{client_prefix}-{uuid4().hex}", protocol=mqtt.MQTTv311)
        demo_host = os.environ.get("PI_DEMO_MQTT_HOST")
        if demo_host is None:
            self._client.username_pw_set("boodi_jetson", password_file.read_text(encoding="utf-8").rstrip("\r\n"))
        else:
            address = IPv4Address(demo_host)
            networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
            if (os.environ.get("APP_ENV") != "development" or host != demo_host
                    or not any(address in IPv4Network(net) for net in networks)):
                raise ValueError("Pi 시연은 개발 환경에서 지정된 팀 전용망 주소로만 실행하세요.")
        self._client.will_set("boodi/system/status", json.dumps(OFFLINE), qos=1, retain=True)
        self._client.max_queued_messages_set(16)
        self._client.reconnect_delay_set(1, 10)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.connect_async(host, 1883, 30)
        self._client.loop_start()

    def _on_connect(self, client, _userdata, _flags, reason, _properties) -> None:
        with self._lock:
            if self._closed:
                return
            if reason.is_failure:
                self._log("mqtt_connection", "rejected", reason=str(reason))
                if reason in ("Bad user name or password", "Not authorized"):
                    client.disconnect()
                return
            self._connected = True
            self._log("mqtt_connection", "success")
            for topic, payload in self._latest.items():
                self._send(topic, payload)

    def _on_disconnect(self, _client, _userdata, _flags, reason, _properties) -> None:
        with self._lock:
            self._connected = False
            self._log("mqtt_disconnect", "success" if self._closed else "failure", reason=str(reason))

    def _send(self, topic: str, payload: Mapping[str, object]) -> mqtt.MQTTMessageInfo:
        qos, retain = TOPICS[topic]
        result = self._client.publish(topic, json.dumps(dict(payload), ensure_ascii=False),
                                      qos=qos, retain=retain)
        self._log("mqtt_publish", "queued" if result.rc == mqtt.MQTT_ERR_SUCCESS else "failure",
                  topic=topic, qos=qos, retain=retain)
        return result

    def publish(self, topic: str, payload: Mapping[str, object]) -> None:
        with self._lock:
            if topic in self._latest:
                self._latest[topic] = payload
            if self._connected and not self._closed:
                self._send(topic, payload)

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            pending = self._send("boodi/system/status", OFFLINE) if self._connected else None
        if pending is not None:
            try:
                pending.wait_for_publish(timeout=2)
            except RuntimeError:
                pass
        self._client.disconnect()
        self._client.loop_stop()
