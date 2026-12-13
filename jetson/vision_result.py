"""Jetson 내부 Vision 결과와 기존 Web·MQTT의 음식 식별자."""

import base64
import json
from dataclasses import dataclass, field, replace
from http.client import HTTPConnection, HTTPException
from sys import float_info
from uuid import uuid4

FOOD_CLASSES = {46: "banana", 47: "apple", 49: "orange", 50: "broccoli", 51: "carrot"}
MAX_PHOTO_BYTES = 128 * 1024
MAX_DETECTION_BYTES = 512 + 4 * ((MAX_PHOTO_BYTES + 2) // 3)


@dataclass(frozen=True)
class VisionResult:
    food: str | None
    conf: float
    latency_ms: float
    person: bool | None = None
    photo: bytes | None = field(default=None, repr=False, compare=False)
    photo_id: str | None = field(default=None, compare=False)

    def payload(self) -> dict:
        # 기존 Web/MQTT 계약에는 person 필드가 없다.
        return {"food": self.food, "conf": self.conf, "latency_ms": self.latency_ms}

    def detection_payload(self) -> dict:
        # 사진은 게임 세션에만 보관한다. 모델 입력과 DB에는 인식값만 넘긴다.
        data = self.payload()
        if self.person is not None:
            data["person"] = self.person
        return data

    def with_photo(self, encoded: object) -> "VisionResult":
        if not isinstance(encoded, str):
            return self
        try:
            jpeg = base64.b64decode(encoded, validate=True)
        except ValueError:
            return self
        if len(jpeg) > MAX_PHOTO_BYTES or not jpeg.startswith(b"\xff\xd8\xff") or not jpeg.endswith(b"\xff\xd9"):
            return self
        return replace(self, photo=jpeg, photo_id=uuid4().hex)

    @property
    def confirmed(self) -> bool:
        return self.food in FOOD_CLASSES.values()

    @classmethod
    def parse(cls, data: object, *, detection: bool = False) -> "VisionResult | None":
        if not isinstance(data, dict) or "food" not in data:
            return None
        food, confidence, latency = data.get("food"), data.get("conf"), data.get("latency_ms")
        person = data.get("person")
        allowed_food = (isinstance(food, str) and food in FOOD_CLASSES.values()) or (
            detection and (food is None or food == "multiple"))
        if (not allowed_food or (person is not None and type(person) is not bool)
                or (food is None and confidence != 0)
                or type(confidence) not in (int, float) or not 0 <= confidence <= 1
                or type(latency) not in (int, float) or not 0 <= latency <= float_info.max):
            return None
        return cls(food, float(confidence), float(latency), person)


class VisionUnavailable(ConnectionError):
    pass


class VisionClient:
    def __init__(self, timeout: float, host: str = "vision", port: int = 8080) -> None:
        self.timeout: float = timeout
        self.host, self.port = host, port

    def detect(self) -> VisionResult | None:
        client = HTTPConnection(self.host, port=self.port, timeout=self.timeout)
        try:
            client.request("POST", "/detect", body=b"", headers={"X-Food-Photo": "1"})
            reply = client.getresponse()
            if reply.status != 200:
                raise VisionUnavailable("Vision을 사용할 수 없습니다.")
            raw: bytes = reply.read(MAX_DETECTION_BYTES + 1)
            if len(raw) <= MAX_DETECTION_BYTES:
                data = json.loads(raw)
                if data is None:
                    return None
                result: VisionResult | None = VisionResult.parse(data, detection=True)
                if result is not None:
                    return result.with_photo(data.get("photo"))
            raise VisionUnavailable("Vision 응답 형식이 잘못되었습니다.")
        except (HTTPException, OSError, ValueError) as error:
            raise VisionUnavailable("Vision 응답을 받지 못했습니다.") from error
        finally:
            client.close()
