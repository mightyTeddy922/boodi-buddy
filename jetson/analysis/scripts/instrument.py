"""Optional runtime entry point. No text, image, identifier, coordinates or model inputs logged."""

from contextvars import ContextVar
from functools import wraps
import json
from time import perf_counter

current = ContextVar("trace", default=None)


def elapsed(t):
    return (perf_counter() - t) * 1000


def install(emit=None):
    from jetson.runtime_session import GameSession
    from jetson.ai_bridge import AIEventBridge
    from llm.runtime import LLMRuntime
    from llm.guard import Guard
    from simulator.ble_codec import CommandCode

    def entry(name):
        func = getattr(GameSession, name)

        @wraps(func)
        async def wrap(self, *args, **kw):
            if current.get() is not None:
                return await func(self, *args, **kw)
            web = name == "_ai_run" and args[2].__name__ == "run_pending_event"
            event = "user_command" if web else ("food_seen" if name == "_feed" else args[4])
            row = dict(
                origin="web" if web else "nano",
                event=event,
                status="incomplete",
                report="none",
                action="none",
            )
            token = current.set(row)
            t = perf_counter()
            try:
                return await func(self, *args, **kw)
            except BaseException:
                row["status"] = "exception"
                raise
            finally:
                row["runtime_ms"] = elapsed(t)
                current.reset(token)
                if "ask_ms" in row:
                    row["first_ms"] = max(0.0, row.pop("ask_ms") - row.get("guard_ms", 0.0))
                if emit is None:
                    print("BOODI_TIMING " + json.dumps(row), flush=True)
                else:
                    emit(row)

        setattr(GameSession, name, wrap)

    def timed(cls, name, key):
        func = getattr(cls, name)

        @wraps(func)
        def wrap(self, *args, **kwargs):
            row = current.get()
            t = perf_counter()
            try:
                result = func(self, *args, **kwargs)
                if row is not None and key is None:
                    row.update(
                        status=result.get("db_status") or "incomplete",
                        action=(result.get("executed_call") or {}).get("name", "none"),
                        report=(result.get("report") or {}).get("source") or "none",
                    )
                return result
            finally:
                if row is not None and key:
                    row[key] = row.get(key, 0.0) + elapsed(t)

        setattr(cls, name, wrap)

    def timed_async(name):
        func = getattr(GameSession, name)

        @wraps(func)
        async def wrap(self, *args, **kw):
            row = current.get()
            if row is None:
                return await func(self, *args, **kw)
            if name == "_command":
                code = kw.get("code") if "code" in kw else args[1]
                key = "state_ms" if code == CommandCode.STATE else "ble_ms"
            else:
                row["event"] = "food_seen"
                key = "vision_ms"
            t = perf_counter()
            try:
                result = await func(self, *args, **kw)
                if name == "_command":
                    row["commands"] = row.get("commands", 0) + 1
                    row["confirmed"] = row.get("confirmed", 0) + int(result == "success")
                return result
            finally:
                row[key] = row.get(key, 0.0) + elapsed(t)

        setattr(GameSession, name, wrap)

    entry("_feed")
    entry("_ai_run")
    timed_async("_capture_food")
    timed_async("_command")
    timed(Guard, "check", "guard_ms")
    timed(LLMRuntime, "ask", "ask_ms")
    timed(LLMRuntime, "report", "second_ms")
    timed(AIEventBridge, "run_event", None)
    timed(AIEventBridge, "run_pending_event", None)


if __name__ == "__main__":
    from jetson.game_runtime import main

    install()
    main()
