#!/usr/bin/env python3
"""Start a frozen ``annzarro-server`` the way the desktop app does and check it serves.

Uses only the standard library, so it runs on a bare CI runner. Checks:

* ``GET /api/v1/datasets`` answers with JSON when it carries the per-run token, and 403 without it;
* ``GET /`` serves the UI page, and its vendored Plotly bundle is served;
* it checks the certificates of web sites with the version of truststore that
  ``app-pins.txt`` names;
* with ``--dataset``, the store is opened by path (as the app's dataset
  browser does), one gene's expression column is read, and a regular-expression
  name search runs with a pattern the quick engine does not take (three optional
  characters), so it needs the ``regex`` package, a compiled extension that must
  be in the bundle;
* with ``--agents`` and ``--dataset``, the bundle trusts the certificate of a public site (this
  asks github.com) and refuses one that nobody vouches for;
* with ``--agents``, agents are on, as a user can switch them on in the app: the
  encrypted address for them answers a program without a certificate with
  ``hello`` and nothing else, its OpenSSL has the post-quantum key exchange, and
  the bundle's own ``agent unlock`` gets a key there after checking AnnZarro's.
  Then an agent connects with ``agent connect --app``, is allowed as the page
  does it, and calls a tool through ``mcp``. On Windows the access lists of the
  folders with keys are printed, and a folder opened to others is refused until
  the command in the refusal has closed it.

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


#: Its certificate is one every system trusts. It has no panel set.
PUBLIC_SITE = "https://github.com"


PINS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app-pins.txt")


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


def check_certificates(run, dataset, port):
    """A panel set asked for by its https address: the certificate of a public site is trusted as this computer trusts it, and the one that
    AnnZarro made for its own address for agents is not. Neither address has a panel set."""
    def ask(address):
        began = time.time()
        code, out, err = run("panel-sets", "check", dataset, address)
        return code, out + err, time.time() - began

    start = ask("https://127.0.0.1:9/set.json")[2]          # nothing listens there: the time of the command itself
    for _ in range(3):          # a site can be out of reach for a moment; a certificate that is not trusted stays so
        code, said, took = ask(PUBLIC_SITE)
        if "could not be fetched" not in said:
            break
        time.sleep(5)
    check(code != 0 and PUBLIC_SITE in said and "could not be fetched" not in said, f"the certificate of {PUBLIC_SITE} is trusted: {said[-300:]!r}")
    check(took - start < 10, f"with the site's answer that took {took - start:.1f} s (at most 10, what a web dataset has to connect)")
    code, said, took = ask(f"https://127.0.0.1:{port}/set.json")
    check(code != 0 and "could not be fetched" in said and "certificate" in said.lower(), f"a certificate nobody vouches for is refused: {said[-300:]!r}")
    check(took - start < 10, f"that took {took - start:.1f} s")


def check_agents(server, log_path, env, cwd, base, dataset):
    def run(*words, stdin=""):
        done = subprocess.run([server, *words], env=env, cwd=cwd, input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=120)
        return done.returncode, done.stdout.strip(), done.stderr.strip()

    def helper(*words):
        return run("agent", *words)

    with open(log_path, errors="replace", encoding="utf-8") as f:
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
    if dataset:
        check_certificates(run, dataset, port)
    code, out, err = helper("unlock")
    check(code == 0 and out.startswith("Unlock key"), f"`agent unlock` gets a key over it {err}")
    connect_an_agent(server, env, cwd, run, base, re.search(r"Unlock key[^:]*: (\S+)", out).group(1))


def connect_an_agent(server, env, cwd, run, base, unlock_key):
    page, headers = "a" * 16, {"X-AnnZarro-Token": TOKEN, "Content-Type": "application/json", "Sec-Fetch-Site": "same-origin"}

    def ask(path, body=None):
        request = urllib.request.Request(f"{base}/api/v1/agent/{path}", headers=headers, data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(request, timeout=30) as reply:
                return json.loads(reply.read())
        except urllib.error.HTTPError as error:
            check(False, f"{path} answered {error.code} {error.read()[:500]!r}")

    def whoami():
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}}
        return run("mcp", "--connect", "--app", "--name", "Smoke", stdin=json.dumps(call) + "\n")

    headers["X-AnnZarro-Owner"] = ask("owner", {"key": unlock_key})["token"]
    waits = subprocess.Popen([server, "agent", "connect", "--app", "--name", "Smoke"], env=env, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    try:
        asked, end = [], time.time() + 60
        while not asked and waits.poll() is None and time.time() < end:
            asked = [g for g in ask(f"state?page={page}&load={page}")["grants"] if g["name"] == "Smoke" and g["status"] == "pending"]
            time.sleep(0.3)
        if asked:
            # the empty folder of the data directory: whoami opens no dataset
            ask(f"grants/{asked[0]['id']}/allow", {"datasets": ["datasets"], "see_view": False, "page": page, "version": asked[0]["version"], "replaces": None})
        else:
            waits.kill()
        said = waits.communicate(timeout=60)[0]
    finally:
        waits.kill()
    check(waits.returncode == 0, f"`agent connect --app` connects once it is allowed: {said.strip()[-600:]}")
    code, out, err = whoami()
    check(code == 0 and "result" in json.loads(out), f"`mcp --connect --app` answers whoami: {out[:300]} {err}")
    if os.name != "nt":
        return
    state, agents = env["ANNZARRO_HOME"], os.path.join(env["USERPROFILE"], ".annzarro-agent", "agents")
    run_dir, key_dir = os.path.join(state, "run"), os.path.join(state, "agent-identity")
    for path in (state, run_dir, run_dir + "\\*", key_dir, key_dir + "\\*", os.path.join(env["USERPROFILE"], ".annzarro"), agents, agents + "\\*"):
        subprocess.run(["icacls", path], check=True)
    subprocess.run(["icacls", agents, "/grant", "*S-1-5-32-545:(OI)(CI)R"], check=True)          # every local account
    code, out, err = whoami()
    closes = re.search(r"open to other accounts of this computer .*Run `(icacls [^`]+)`", out + err)
    check(closes is not None and '"result"' not in out, f"a folder with keys that others can read is refused: {out} {err}")
    subprocess.run(closes.group(1), check=True)
    code, out, err = whoami()
    check(code == 0 and "result" in json.loads(out), f"the command in the refusal closes it: {err}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("server", help="path to the frozen annzarro-server executable")
    p.add_argument("--dataset", help="an AnnData .zarr store to open and read a gene from")
    p.add_argument("--port", type=int, default=8865, help="first port to try (default 8865)")
    p.add_argument("--agents", action="store_true", help="switch agents on, check the encrypted address for them and connect one")
    p.add_argument("--timeout", type=float, default=180, help="seconds to wait for startup")
    args = p.parse_args(argv)

    port = free_port(args.port)
    base = f"http://127.0.0.1:{port}"
    tmp = tempfile.mkdtemp(prefix="annzarro-smoke-")
    data_dir = os.path.join(tmp, "data")
    os.makedirs(os.path.join(data_dir, "datasets"))
    # The variables the app sets, from the file the app reads (electron/server-env.json).
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "electron", "server-env.json"), encoding="utf-8") as f:
        app_env = json.load(f)
    global TOKEN
    TOKEN = secrets.token_urlsafe(32)
    home = os.path.join(tmp, "home")         # the app's endpoint file and the agent's key go there, not to the user's
    os.mkdir(home, 0o700)
    env = dict(os.environ, HOME=home, USERPROFILE=home, ANNZARRO_HOME=os.path.join(tmp, "state"), ANNZARRO_REQUIRE_TOKEN=TOKEN, **app_env)
    env.pop("ANNZARRO_AGENT_HOME", None)
    # Same arguments as annzarro/desktop/electron/main.js.
    cmd = [os.path.abspath(args.server), "start", "--host", "127.0.0.1", "--port", str(port),
           "--data-dir", data_dir, "--auth-disabled", "--no-browser", *(["--agents"] if args.agents else [])]
    print("+", " ".join(cmd), flush=True)
    log_path = os.path.join(tmp, "server.log")
    log = open(log_path, "w", encoding="utf-8")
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

        with open(PINS, encoding="utf-8") as f, open(log_path, errors="replace", encoding="utf-8") as said:
            pinned = re.search(r"^truststore==(\S+)", f.read(), re.M).group(1)
            line = re.search(r"Certificates of web sites: (.*)", said.read())
        check(line is not None and f"(truststore {pinned})" in line.group(1),
              f"the bundle checks web sites with truststore {pinned}, and says: {line and line.group(1)}")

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
            check_agents(os.path.abspath(args.server), log_path, env, tmp, base, args.dataset and os.path.abspath(args.dataset))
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
            with open(log_path, errors="replace", encoding="utf-8") as f:
                print(f.read()[-20000:])
        shutil.rmtree(tmp, ignore_errors=True)
    print("smoke test passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
