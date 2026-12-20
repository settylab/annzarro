"""Python runs this file at its start when its directory is on PYTHONPATH (tests/integration/test_export_present_state.py puts it there).

In the server that ``annzarro export`` starts it wraps ``waitress.serve``, so that the real server answers late or not at all, by the rules
in the JSON file ``AZ_HOLD``; nothing else is changed, and in every other process it does nothing. ``AZ_HOLD_LOG`` names a JSON lines file that gets one line
when a request arrives and one when it is answered: a test reads there that the order it asked for is the order there was.

A rule is ``{path, body, not_body, read, first, last, delay, hang, status}``; the first that matches a request is used. ``path`` and ``body`` are regular
expressions. ``first`` and ``last`` say which requests of one key it takes, counted from 1; a key is the path and the body WITHOUT the
cells of its sets, so "the same question about other cells" is the second request of its key. ``read`` takes only a question whose sets all hold
cells: one that is asked of a table before it has its rows is about an empty set, and its answer decides nothing.

``AZ_HOLD`` may also be a directory: then each page has rules of its own, ``<run>.json``, where ``run`` is what the page sends as the header
``X-Held-Run``; it counts its requests apart from the other pages', its log is ``<run>.jsonl``, and what hangs goes on when ``<run>.released`` is there.
"""
import os

if os.environ.get("AZ_HOLD"):
    import base64
    import io
    import json
    import re
    import sys
    import threading
    import time

    LOCK, SEEN = threading.Lock(), {}

    def say(log, **line):
        if log:
            with LOCK, open(log, "a") as out:
                out.write(json.dumps({"t": time.time(), **line}) + "\n")

    def bare(value):
        """A request's JSON without the packed cells of its sets."""
        if isinstance(value, dict):
            return {k: bare(v) for k, v in value.items()}
        if isinstance(value, list):
            return [bare(v) for v in value]
        return "<packed>" if isinstance(value, str) and len(value) > 60 else value

    def read(body):
        """Whether every set of cells that a request sends holds cells (true for a request without sets)."""
        try:
            sets = (json.loads(body).get("sets") or {}) if body else {}
        except ValueError:
            return True
        return all(any(base64.b64decode(s["data"])) for s in sets.values() if s.get("encoding") == "bitset-base64")

    def hold(app):
        where = os.environ["AZ_HOLD"]
        pages = os.path.isdir(where)

        def held(environ, start_response):
            path, body, run = environ.get("PATH_INFO", ""), "", environ.get("HTTP_X_HELD_RUN", "")
            if "/api/" not in path or (pages and not run):
                return app(environ, start_response)
            log, released = (os.path.join(where, run + ".jsonl"), os.path.join(where, run + ".released")) if pages else (os.environ.get("AZ_HOLD_LOG"), None)
            with open(os.path.join(where, run + ".json") if pages else where) as f:
                written = f.read()
            rules = json.loads(written)
            if environ.get("REQUEST_METHOD") == "POST":
                raw = environ["wsgi.input"].read(int(environ.get("CONTENT_LENGTH") or 0))
                environ["wsgi.input"] = io.BytesIO(raw)
                body = raw.decode("utf-8", "replace")
            try:
                key = path + json.dumps(bare(json.loads(body)), sort_keys=True) if body else path + environ.get("QUERY_STRING", "")
            except ValueError:
                key = path + body
            key = f"{run} {written} {key}"                     # counted anew when a test writes other rules: what was asked before an edit is no first question
            with LOCK:
                nth = SEEN[key] = SEEN.get(key, 0) + 1
                number = sum(SEEN.values())
            used, rule = next(((i, r) for i, r in enumerate(rules) if re.search(r.get("path", ""), path) and re.search(r.get("body", ""), body)
                         and not (r.get("not_body") and re.search(r["not_body"], body)) and (not r.get("read") or read(body)) and r.get("first", 1) <= nth <= r.get("last", nth)), (None, {}))
            if rule.get("hang") and released and os.path.exists(released):
                used, rule = None, {}                          # asked after the page was let go: nothing holds this one
            say(log, at="asked", number=number, path=path, nth=nth, held=next((k for k in ("hang", "status", "delay") if rule.get(k)), ""), rule=used, body=body)
            if rule.get("hang"):
                end = time.monotonic() + 600
                while time.monotonic() < end and not (released and os.path.exists(released)):
                    time.sleep(0.1)
            time.sleep(rule.get("delay", 0))
            if rule.get("status"):
                say(log, at="refused", number=number)
                start_response(f"{rule['status']} Held", [("Content-Type", "application/json")])
                return [json.dumps({"error": "held back by the test", "message": "held back by the test"}).encode()]
            out = app(environ, start_response)
            say(log, at="answered", number=number)
            return out
        return held

    if "start" in getattr(sys, "orig_argv", sys.argv):
        import waitress
        _serve = waitress.serve
        waitress.serve = lambda app, **options: _serve(hold(app), **{**options, "threads": max(64, options.get("threads", 0))})
