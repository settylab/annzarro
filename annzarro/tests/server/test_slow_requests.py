"""A request that took the server long is one warning in the log, with its kind, its time and its status (telemetry.SlowRequests)."""
import logging

import pytest
from flask import Flask, abort

from annzarro.server import telemetry


@pytest.fixture
def app(monkeypatch):
    """An app whose requests take as long as `app.takes` says, by a clock of its own."""
    app = Flask(__name__)
    app.takes, app.now = 0.0, 100.0

    @app.route("/api/v1/data/obs/<path:name>")
    def obs(name):
        app.now += app.takes
        return "ok" if name != "missing" else abort(404)

    @app.route("/api/v1/data/breaks")
    def breaks():
        app.now += app.takes
        raise RuntimeError("no")

    made = telemetry.SlowRequests
    monkeypatch.setattr(telemetry, "SlowRequests", lambda wsgi_app: made(wsgi_app, clock=lambda: app.now))
    telemetry.install(app)
    return app


def _said(caplog):
    return [r.getMessage() for r in caplog.records if r.name == telemetry.logger.name and r.levelno == logging.WARNING]


def test_a_slow_request_is_one_line_without_the_path(app, caplog):
    app.takes = 12.34
    assert app.test_client().get("/api/v1/data/obs/secret-name?dataset_path=/srv/secret.zarr").status_code == 200
    assert _said(caplog) == ["Slow request: GET data/obs took 12.3 s (status 200)"]


def test_a_quick_request_says_nothing(app, caplog):
    app.takes = telemetry.SLOW_REQUEST_S - 0.01
    app.test_client().get("/api/v1/data/obs/x")
    assert _said(caplog) == []


@pytest.mark.parametrize("path, said", [("obs/missing", "GET data/obs took 11.0 s (status 404)"), ("breaks", "GET data/breaks took 11.0 s (status 500)")])
def test_a_slow_failure_is_said_too(app, caplog, path, said):
    app.takes = 11
    app.test_client().get(f"/api/v1/data/{path}")
    assert _said(caplog) == [f"Slow request: {said}"]
