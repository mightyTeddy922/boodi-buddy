import json
import os
import queue


class MqttBus:
    """boodi/say(입력), boodi/state·boodi/log·boodi/report(출력)."""

    def __init__(self):
        import paho.mqtt.client as mqtt
        self.inbox = queue.Queue(maxsize=20)
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        if os.getenv("MQTT_USERNAME"):
            self.client.username_pw_set(os.environ["MQTT_USERNAME"], os.getenv("MQTT_PASSWORD"))
        self.client.on_connect = lambda c, *_: c.subscribe("boodi/say", 1)
        self.client.on_message = self._message
        self.client.connect_async(os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "1883")))
        self.client.loop_start()

    def _message(self, _c, _u, msg):
        text = msg.payload.decode("utf-8", "replace").strip()[:200]
        if text and not self.inbox.full():
            self.inbox.put(text)

    def publish(self, topic, data):
        self.client.publish("boodi/" + topic, json.dumps(data, ensure_ascii=False), 1, retain=topic == "state")


class LocalBus:
    """MQTT 없이 개발할 때: 화면에 출력만 한다."""

    def __init__(self, echo=True):
        self.inbox, self.sent, self.echo = queue.Queue(), [], echo

    def publish(self, topic, data):
        self.sent.append((topic, data))
        if self.echo and topic == "report":
            print("부디버디>", data["text"])
