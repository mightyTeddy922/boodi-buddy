"""Jetson 내부 Vision 결과와 기존 Web·MQTT의 음식 식별자."""

import json
from dataclasses import asdict, dataclass
from http.client import HTTPConnection, HTTPException
from sys import float_info

FOOD_CLASSES = {46: "banana", 47: "apple", 49: "orange", 50: "broccoli", 51: "carrot"}


@dataclass(frozen=True)
class VisionResult:
    food: str | None
    conf: float
    latency_ms: float
    person: bool | None = None

    def payload(self) -> dict:
        # 기존 Web/MQTT 계약에는 person 필드가 없다.
        return {"food": self.food, "conf": self.conf, "latency_ms": self.latency_ms}

    def detection_payload(self) -> dict:
        data = asdict(self)
        if self.person is None:
            data.pop("person")
        return data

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
            client.request("POST", "/detect", body=b"")
            reply = client.getresponse()
            if reply.status != 200:
                raise VisionUnavailable("Vision을 사용할 수 없습니다.")
            raw: bytes = reply.read(513)
            if len(raw) <= 512:
                data = json.loads(raw)
                if data is None:
                    return None
                result: VisionResult | None = VisionResult.parse(data, detection=True)
                if result is not None:
                    return result
            raise VisionUnavailable("Vision 응답 형식이 잘못되었습니다.")
        except (HTTPException, OSError, ValueError) as error:
            raise VisionUnavailable("Vision 응답을 받지 못했습니다.") from error
        finally:
            client.close()
