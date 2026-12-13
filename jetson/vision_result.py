"""Jetson 내부 Vision 결과와 기존 Web·MQTT의 음식 식별자."""

import json
from dataclasses import asdict, dataclass
from http.client import HTTPConnection, HTTPException
from sys import float_info

FOOD_CLASSES = {46: "banana", 47: "apple", 49: "orange", 50: "broccoli", 51: "carrot"}


@dataclass(frozen=True)
class VisionResult:
    food: str
    conf: float
    latency_ms: float

    def payload(self) -> dict[str, str | float]:
        return asdict(self)

    @classmethod
    def parse(cls, data: object) -> "VisionResult | None":
        if not isinstance(data, dict):
            return None
        food, confidence, latency = data.get("food"), data.get("conf"), data.get("latency_ms")
        if (not isinstance(food, str) or food not in FOOD_CLASSES.values()
                or type(confidence) not in (int, float) or not 0 <= confidence <= 1
                or type(latency) not in (int, float) or not 0 <= latency <= float_info.max):
            return None
        return cls(food, float(confidence), float(latency))


class VisionUnavailable(ConnectionError):
    pass


class VisionClient:
    def __init__(self, timeout: float) -> None:
        self.timeout: float = timeout

    def detect(self) -> VisionResult | None:
        client = HTTPConnection("vision", port=8080, timeout=self.timeout)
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
                result: VisionResult | None = VisionResult.parse(data)
                if result is not None:
                    return result
            raise VisionUnavailable("Vision 응답 형식이 잘못되었습니다.")
        except (HTTPException, OSError, ValueError) as error:
            raise VisionUnavailable("Vision 응답을 받지 못했습니다.") from error
        finally:
            client.close()
