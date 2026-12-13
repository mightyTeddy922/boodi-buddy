"""llama-server(OpenAI 호환, --jinja) 호출. 로컬 주소만 쓰며 클라우드 추론은 하지 않는다."""
import json
import urllib.request

from edge.llm import rules
from edge.llm.context import messages
from edge.llm.functions import TOOLS


def parse(message):
    """응답 메시지를 (호출 또는 None, 대사)로 바꾼다. 깨진 호출은 검증기가 거르도록 남긴다."""
    say = (message.get("content") or "").strip()
    calls = message.get("tool_calls") or []
    if not calls:
        return None, say
    if len(calls) > 1:
        return {"name": "여러 호출", "args": None}, say
    fn = calls[0].get("function", {})
    args = fn.get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args or "{}")
        except ValueError:
            args = None
    return {"name": fn.get("name"), "args": args}, say


class LlamaClient:
    source = "llm"

    def __init__(self, url, timeout_s):
        self.url, self.timeout = url, timeout_s

    def decide(self, ctx):
        body = {"messages": messages(ctx), "tools": TOOLS, "temperature": 0, "max_tokens": 128,
                "chat_template_kwargs": {"enable_thinking": False}}
        req = urllib.request.Request(self.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            data = json.load(r)
        self.last = data
        return parse(data["choices"][0]["message"])


class RuleClient:
    source = "rules"

    def decide(self, ctx):
        return rules.decide(ctx), ""
