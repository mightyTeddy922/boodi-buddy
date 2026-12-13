import os
from pathlib import Path

from flask import Flask, Response, send_from_directory

from auth import load_auth_settings, register_auth
from game_api import game_api

WEB_DIRECTORY = Path(__file__).resolve().parent

app = Flask(__name__, static_folder=WEB_DIRECTORY / "static", static_url_path="/static")
port = os.environ.get("WEB_PORT", "5000")
setup_hosts = (
    frozenset({f"127.0.0.1:{port}", f"localhost:{port}"})
    if os.environ.get("WEB_BIND_IP") == "127.0.0.1" else frozenset()
)
register_auth(app, load_auth_settings(), setup_hosts=setup_hosts)
app.register_blueprint(game_api)


@app.get("/")
def index() -> Response:
    return send_from_directory(WEB_DIRECTORY, "index.html")
