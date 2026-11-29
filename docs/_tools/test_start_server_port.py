"""Fail-before test of shots.start_server: a foreign listener on the port must make it exit.

  START_LINKS_PORT=8895 python docs/_tools/test_start_server_port.py   (port 8895 to 8899)
1. a dummy HTTP server holds the port: start_server exits with "port N already answers" (before,
   it returned as soon as the dummy answered and the shoot ran against it);
2. on a free port it returns our own process, alive, whose log says it bound the port.
"""
import http.server
import os
import sys
import tempfile
import signal
import subprocess
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shots  # noqa: E402

port = int(os.environ.get("START_LINKS_PORT", "8895"))
tmp = Path(tempfile.mkdtemp(prefix="ss-port-"))
data = tmp / "data"
data.mkdir()
log = tmp / "server.log"
annzarro = str(Path(sys.executable).parent / "annzarro")

# every server the test starts is stopped in the end, also when an assertion fails (against the
# old start_server, which returns a process that never bound the port, it would stay running)
started = []
_popen = subprocess.Popen


def _recording_popen(*a, **k):
    proc = _popen(*a, **k)
    started.append(proc)
    return proc


subprocess.Popen = _recording_popen

dummy = http.server.ThreadingHTTPServer(("127.0.0.1", port), http.server.SimpleHTTPRequestHandler)
threading.Thread(target=dummy.serve_forever, daemon=True).start()
try:
    try:
        shots.start_server(annzarro, port, log, data_dir=data)
    except SystemExit as e:
        assert f"port {port} already answers" in str(e), e
    else:
        raise AssertionError("start_server returned although a foreign server holds the port")
    dummy.shutdown()
    dummy.server_close()

    proc = shots.start_server(annzarro, port, log, data_dir=data)
    try:
        assert proc.poll() is None and f"Serving on http://127.0.0.1:{port}" in log.read_text()
    finally:
        shots.stop_server(proc)
    print("OK")
finally:
    for proc in started:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        proc.wait()
    dummy.server_close()
