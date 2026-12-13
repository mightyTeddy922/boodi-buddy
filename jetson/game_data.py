import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from jetson.runtime_status import STATUS_FILE, read_runtime_status

DATA_DIRECTORY = Path("/app/data/sqlite").absolute()
DATABASE = f"{(DATA_DIRECTORY / 'boodi.db').as_uri()}?mode=ro"
FINAL_STATES = {"success", "failed", "unknown"}


def state(db: sqlite3.Connection, pet: sqlite3.Row) -> dict:
    system, environment, vision = read_runtime_status(DATA_DIRECTORY / STATUS_FILE)
    return {
        "pet": dict(pet),
        "pet_options": [
            dict(row) for row in db.execute("SELECT pet_id, name FROM pets WHERE delete_yn = 'N' ORDER BY pet_id")
        ],
        "env": environment,
        "vision": vision.payload() if vision is not None else None,
        "system": system,
    }


def history(db: sqlite3.Connection, limit: int, pet_id: int) -> dict:
    events = [
        {key: value for key, value in dict(row).items() if value is not None}
        for row in db.execute(
            """SELECT event_id, report_text AS text, created_at, request_id, execution_status,
                      CASE WHEN execution_status = 'success' AND json_valid(input_json) THEN
                          CASE WHEN json_type(input_json, '$.animation_id') = 'integer'
                                 AND json_extract(input_json, '$.animation_id') BETWEEN 0 AND 7
                               THEN json_extract(input_json, '$.animation_id') END
                      END AS animation_id
               FROM game_events
               WHERE pet_id = ? AND delete_yn = 'N' AND report_text IS NOT NULL
                 AND execution_status IN ('success', 'failed', 'unknown')
               ORDER BY created_at DESC, event_id DESC
               LIMIT ?""",
            (pet_id, limit),
        )
    ]
    walks = [
        dict(row)
        for row in db.execute(
            """SELECT session_id, campus_minutes, hp_gain, settled_at
               FROM walk_sessions
               WHERE pet_id = ? AND delete_yn = 'N'
               ORDER BY settled_at DESC, session_id DESC
               LIMIT ?""",
            (pet_id, limit),
        )
    ]
    visits = defaultdict(list)
    if walks:
        session_ids = [walk["session_id"] for walk in walks]
        placeholders = ", ".join("?" for _ in session_ids)
        for row in db.execute(
            f"""SELECT v.session_id, v.place_id, p.name
                FROM walk_visits AS v
                INNER JOIN campus_places AS p ON p.place_id = v.place_id
                WHERE v.delete_yn = 'N' AND v.session_id IN ({placeholders})
                ORDER BY v.session_id, v.place_id""",
            session_ids,
        ):
            visits[row["session_id"]].append((row["place_id"], row["name"]))
    for walk in walks:
        places = visits[walk["session_id"]]
        walk["place_ids"] = [place_id for place_id, _ in places]
        walk["place_names"] = [name for _, name in places]
    return {"pet_id": pet_id, "events": events, "walks": walks}


def chat_result(db: sqlite3.Connection, request_id: str, pet_id: int) -> tuple[int, dict]:
    row = db.execute(
        """SELECT request_id, event_id, report_text AS text, execution_status
           FROM game_events
           WHERE request_id = ? AND pet_id = ? AND event_type = 'user_command' AND delete_yn = 'N'""",
        (request_id, pet_id),
    ).fetchone()
    if row is None:
        return 404, {}
    code = row["execution_status"]
    if code in {"pending", "processing"}:
        return 202, {"request_id": request_id, "execution_status": code}
    if code in FINAL_STATES and row["text"] is not None:
        return 200, dict(row)
    return 503, {}


def read_game_data(target: str) -> tuple[int, dict]:
    url = urlsplit(target)
    request_id = re.fullmatch(r"/chat/([A-Za-z0-9_-]{1,64})", url.path)
    if url.path not in {"/state", "/history"} and request_id is None:
        return 404, {}
    limit = parse_qs(url.query).get("limit", ["20"])[0]
    if url.path == "/history" and not re.fullmatch(r"[1-9][0-9]?|100", limit):
        return 400, {}
    with closing(sqlite3.connect(DATABASE, uri=True)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        pet = db.execute(
            """SELECT pet_id, name, character_code, satiety, happiness, energy, sleeping
               FROM pets
               WHERE pet_id = (
                   SELECT pet_id FROM active_pet WHERE selection_id = 1 AND delete_yn = 'N'
               ) AND delete_yn = 'N'""",
        ).fetchone()
        if pet is None:
            return 503, {}
        if url.path == "/state":
            return 200, state(db, pet)
        if url.path == "/history":
            return 200, history(db, int(limit), pet["pet_id"])
        return chat_result(db, request_id[1], pet["pet_id"])


class GameDataHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        try:
            status, payload = read_game_data(self.path)
        except sqlite3.Error:
            status, payload = 503, {}
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), GameDataHandler).serve_forever()
