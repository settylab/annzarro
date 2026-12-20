#!/usr/bin/env python3
"""Start a frozen ``annzarro-server`` the way the desktop app does and check it serves.

Uses only the standard library, so it runs on a bare CI runner. Checks:

* ``GET /api/v1/datasets`` answers with JSON when it carries the per-run token, and 403 without it;
* ``GET /`` serves the UI page, and its vendored Plotly bundle is served;
* with ``--dataset``, the store is opened by path (as the app's dataset
  browser does), one gene's expression column is read, and a regular-expression
  name search runs with a pattern the quick engine does not take (three optional
  characters), so it needs the ``regex`` package, a compiled extension that must
  be in the bundle;
* with ``--agents``, agents are on, as a user can switch them on in the app: the
  encrypted address for them answers a program without a certificate with
  ``hello`` and nothing else, its OpenSSL has the post-quantum key exchange, and
  the bundle's own ``agent unlock`` gets a key there after checking AnnZarro's.

    python annzarro/desktop/scripts/smoke_server.py PATH/TO/annzarro-server \
        [--dataset bm_aging.zarr] [--port 8865] [--agents]
"""

import argparse
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request


def free_port(start):
    for port in range(start, start + 50):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise SystemExit(f"no free port in {start}..{start + 49}")


TOKEN = None      # set in main(): the app's per-run secret, sent as the app's window sends it


def get(url, timeout=30, token=True):
    request = urllib.request.Request(url, headers={"X-AnnZarro-Token": TOKEN} if token and TOKEN else {})
    with urllib.request.urlopen(request, timeout=timeout) as r:
        return r.status, r.headers.get("Content-Type", ""), r.read()


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        raise SystemExit(1)


def ask_entrance(port, path):
    """``(status, body, protocol)`` of one request without a certificate. The key is the bundled helper's to check, not this script's."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    with socket.create_connection(("127.0.0.1", port), timeout=30) as raw, context.wrap_socket(raw) as sock:
        protocol = sock.version()           # nothing to ask once the server has closed
        sock.sendall(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
        reply = b"".join(iter(lambda: sock.recv(65536), b""))
        head, _, body = reply.partition(b"\r\n\r\n")
        return int(head.split()[1]), body, protocol


def check_agents(server, log_path, env, cwd):
    def helper(*words):
        done = subprocess.run([server, "agent", *words], env=env, cwd=cwd, capture_output=True, text=True, timeout=120)
        return done.returncode, done.stdout.strip(), done.stderr.strip()

    with open(log_path, errors="replace") as f:
        said = re.search(r"Agents connect to https://127\.0\.0\.1:(\d+)  key (AZS1-\S+)", f.read())
    check(said is not None, "the start names the encrypted address for agents and its key")
    port, key = int(said.group(1)), said.group(2)
    code, out, err = helper("fingerprint")
    check(code == 0 and out == key, f"`agent fingerprint` prints the same key {err}")
    status, body, protocol = ask_entrance(port, "/api/v1/agent/hello")
    hello = json.loads(body) if status == 200 else {}
    check(hello.get("annzarro") is True and protocol == "TLSv1.3", f"its hello answers over {protocol}: {body[:200]!r}")
    check(hello.get("hybrid") is True, "the bundle's OpenSSL has the post-quantum key exchange")
    for path in ("/", "/api/v1/datasets", "/api/v1/config"):
        status, body, _ = ask_entrance(port, path)
        check(status in (403, 404), f"{path} is not there without an agent's certificate ({status})")
    code, out, err = helper("unlock")
    check(code == 0 and out.startswith("Unlock key"), f"`agent unlock` gets a key over it {err}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("server", help="path to the frozen annzarro-server executable")
    p.add_argument("--dataset", help="an AnnData .zarr store to open and read a gene from")
    p.add_argument("--port", type=int, default=8865, help="first port to try (default 8865)")
    p.add_argument("--agents", action="store_true", help="switch agents on and check the encrypted address for them")
    p.add_argument("--timeout", type=float, default=180, help="seconds to wait for startup")
    args = p.parse_args(argv)

    port = free_port(args.port)
    base = f"http://127.0.0.1:{port}"
    tmp = tempfile.mkdtemp(prefix="annzarro-smoke-")
    data_dir = os.path.join(tmp, "data")
    os.makedirs(os.path.join(data_dir, "datasets"))
    # The variables the app sets, from the file the app reads (electron/server-env.json).
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "electron", "server-env.json")) as f:
        app_env = json.load(f)
    global TOKEN
    TOKEN = secrets.token_urlsafe(32)
    env = dict(os.environ, ANNZARRO_HOME=os.path.join(tmp, "state"), ANNZARRO_REQUIRE_TOKEN=TOKEN, **app_env)
    # Same arguments as annzarro/desktop/electron/main.js.
    cmd = [os.path.abspath(args.server), "start", "--host", "127.0.0.1", "--port", str(port),
           "--data-dir", data_dir, "--auth-disabled", "--no-browser", *(["--agents"] if args.agents else [])]
    print("+", " ".join(cmd), flush=True)
    log_path = os.path.join(tmp, "server.log")
    log = open(log_path, "w")
    started = time.time()
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=tmp, env=env)
    ok = False
    try:
        while True:
            if proc.poll() is not None:
                raise SystemExit(f"server exited with code {proc.returncode} before answering")
            if time.time() - started > args.timeout:
                raise SystemExit(f"server did not answer within {args.timeout:.0f}s")
            try:
                status, ctype, body = get(base + "/api/v1/datasets", timeout=5)
                break
            except OSError:
                time.sleep(0.5)
        check(status == 200 and "json" in ctype,
              f"/api/v1/datasets answered after {time.time() - started:.1f}s: {body[:200]!r}")
        json.loads(body)

        try:
            get(base + "/api/v1/datasets", token=False)
            refused = False
        except urllib.error.HTTPError as e:
            refused = e.code == 403
        check(refused, "a request without the app's token is refused (403)")

        status, _, body = get(base + "/api/v1/config")
        check(status == 200 and json.loads(body).get("electron_mode") is True,
              "/api/v1/config reports electron_mode (the app's variables reach the server)")

        status, ctype, body = get(base + "/")
        check(status == 200 and b"<html" in body.lower(), f"/ serves the UI ({len(body)} bytes)")
        html = body.decode("utf-8", "replace")
        plotly = re.search(r'["\']([^"\']*vendor/[^"\']*plotly[^"\']*\.js)', html)
        check(plotly is not None, "UI page references the vendored Plotly bundle")
        status, _, body = get(urllib.parse.urljoin(base + "/", plotly.group(1)))
        check(status == 200 and len(body) > 1_000_000,
              f"{plotly.group(1)} served ({len(body)} bytes)")

        if args.dataset:
            ds = os.path.abspath(args.dataset)
            q = urllib.parse.quote(ds, safe="")
            status, _, body = get(f"{base}/api/v1/data/genes?dataset_path={q}", timeout=120)
            genes = json.loads(body)
            names = genes.get("genes") if isinstance(genes, dict) else genes
            check(status == 200 and bool(names),
                  f"gene list read from {os.path.basename(ds)}: {len(names)} genes")
            status, ctype, body = get(f"{base}/api/v1/data/X?dataset_path={q}&cols=0",
                                      timeout=120)
            column = json.loads(body).get("data") if status == 200 else None
            check(bool(column), f"expression of {names[0]} (column 0 of X) read: "
                  f"{len(column or [])} cells, {len(body)} bytes, {ctype}")
            status, _, body = get(f"{base}/api/v1/data/names?dataset_path={q}&entity=genes"
                                  f"&mode=regex&q={urllib.parse.quote('.?.?.?' + re.escape(names[0][-1]))}", timeout=120)
            check(status == 200 and json.loads(body).get("matches"),
                  f"regular-expression name search answered: {body[:120]!r}")

        if args.agents:
            check_agents(os.path.abspath(args.server), log_path, env, tmp)
        ok = True
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
        if not ok:
            print("---- server log ----")
            with open(log_path, errors="replace") as f:
                print(f.read()[-20000:])
        shutil.rmtree(tmp, ignore_errors=True)
    print("smoke test passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
