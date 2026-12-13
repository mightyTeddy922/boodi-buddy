"""Run against a fresh, isolated Compose database seeded with seed-dev.sql."""
import json
import sqlite3
from contextlib import closing
from http.cookiejar import CookieJar
from pathlib import Path
from queue import Queue
from threading import Event
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

from paho.mqtt import client as mqtt

BROKER = "mosquitto"
URL = "http://control-panel:5100"
HOST = "127.0.0.1:15011"
DB = "/app/data/sqlite/boodi.db"

inbox = Queue()
subscribed = Event()
client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv311)
client.username_pw_set("boodi_web", Path("/fixtures/boodi_web").read_text(encoding="utf-8"))
client.on_message = lambda _client, _data, message: inbox.put(message)
client.on_subscribe = lambda *_args: subscribed.set()
client.connect(BROKER, 1883)
client.subscribe("boodi/#", qos=1)
client.loop_start()


def receive(topic, expected, qos, retained=False):
    while True:
        message = inbox.get(timeout=5)
        if message.topic == topic:
            payload = json.loads(message.payload)
            if payload == expected:
                assert (message.qos, message.retain) == (qos, retained)
                return


opener = build_opener(HTTPCookieProcessor(CookieJar()))
with opener.open(Request(URL + "/api/session", headers={"Host": HOST}), timeout=5) as response:
    token = json.load(response)["csrf_token"]


def act(action, **data):
    request = Request(URL + "/api/actions", json.dumps({"action": action, **data}).encode(), {
        "Host": HOST, "Origin": "http://" + HOST, "Content-Type": "application/json", "X-CSRF-Token": token,
    })
    with opener.open(request, timeout=6) as response:
        return json.load(response)


try:
    assert subscribed.wait(5)
    pet = {"pet_id": 1, "name": "상상부기", "satiety": 30, "happiness": 50, "energy": 50, "sleeping": 0}
    receive("boodi/pet/state", pet, qos=1, retained=True)
    assert act("connection", connected=True)["state_args"] == [1, 30, 50, 50, 0]
    system = {"online": True, "arduino_connected": True, "walking": False}
    receive("boodi/system/status", system, qos=1)
    act("env", temperature=24, humidity=60)
    receive("boodi/sensor/env", {"temp": 24, "humidity": 60}, qos=0)
    act("vision", food="banana", confidence_percent=90, latency_ms=25)
    receive("boodi/ai/vision", {"food": "banana", "conf": 0.9, "latency_ms": 25}, qos=0)
    act("ack-mode", mode="failure")
    walk_id = act("start-walk", mode="gps")["walk_id"]
    receive("boodi/system/status", {**system, "walking": True}, qos=1)
    act("gps", fix="campus", seconds=70)
    with closing(sqlite3.connect(DB)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            act("finish-walk")
        except HTTPError as error:
            assert error.code == 503
        else:
            raise AssertionError("A locked database must reject settlement")
        finally:
            db.rollback()
        receive("boodi/system/status", system, qos=1)
        assert db.execute("SELECT COUNT(*) FROM walk_sessions WHERE session_id = ?", (walk_id,)).fetchone() == (0,)
        assert act("resend-walk")["walk_waiting"]
        walk = {"session_id": walk_id, "campus_minutes": 1, "place_ids": [], "hp_gain": 1}
        receive("boodi/event/walk", walk, qos=1)
        receive("boodi/pet/state", {**pet, "energy": 51}, qos=1)
        act("ack-mode", mode="success")
        synced = act("resend-walk")
        assert synced["walk_id"] is None
        assert synced["state_args"] == [1, 30, 50, 51, 0]
        assert db.execute("SELECT energy FROM pets WHERE pet_id = 1").fetchone() == (51,)
        assert db.execute("SELECT campus_minutes, hp_gain FROM walk_sessions WHERE session_id = ?",
                          (walk_id,)).fetchall() == [(1, 1)]
        act("connection", connected=False)
        assert act("connection", connected=True)["state_args"] == [1, 30, 50, 51, 0]
        shaken = act("shake")
        assert shaken["state_args"] == [1, 30, 55, 51, 0]
        assert db.execute("SELECT happiness FROM pets WHERE pet_id = 1").fetchone() == (55,)
        receive("boodi/pet/state", {**pet, "energy": 51, "happiness": 55}, qos=1)
        assert act("resend-command")["pet_state"]["happiness"] == 55
    print("SQLite rollback, settlement, retry, shake happiness, and MQTT messages verified")
finally:
    client.disconnect()
    client.loop_stop()
