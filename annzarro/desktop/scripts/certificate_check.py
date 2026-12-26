#!/usr/bin/env python3
"""Record whether a frozen ``annzarro-server`` accepts the certificate of a public https site. It fails nothing: it prints what it saw.

``agent check`` of the bundle is pointed at the site through a relay of this script (``--proxy``). The relay hands on the TLS handshake
and nothing after it, so the site gets no request and no word of AnnZarro. Two controls on a server of this script, whose certificate
nobody knows: it must be refused, and accepted where ``--ca`` names it.

    python annzarro/desktop/scripts/certificate_check.py PATH/TO/annzarro-server [--site github.com] [--this-python]
"""
import argparse
import os
import platform
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import threading

# a well-formed string of a prompt, of no AnnZarro
PROMPT = "AZC1-EBRL-UUL3-9SJ2-UK5Z-Z35W-3MWS-QK62-3XDQ-MM7E-Y2YV-4Z6Q-Q4KH-L6CY-WH27-D73S-DF"
OWN = "certificate.invalid"
CHANGE, ALERT, HANDSHAKE, DATA = 20, 21, 22, 23     # the types of a TLS record
AN_ALERT = 19                                       # the length of an encrypted alert in TLS 1.3; a Finished is longer
ACCEPTED, REFUSED, UNKNOWN = "ACCEPTED", "NOT TRUSTED", "NOT KNOWN"


def _exactly(sock, n):
    data = b""
    while len(data) < n:
        more = sock.recv(n - len(data))
        if not more:
            raise EOFError
        data += more
    return data


class Relay:
    """An HTTP proxy for one name on port 443. ``went_on``: the program sent more than an alert after the site's certificate."""

    def __init__(self, name, address):
        self.name, self.address, self.went_on, self.answered = name, address, False, False
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.listener.getsockname()[1]}"
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                sock, _ = self.listener.accept()
            except OSError:
                return
            with sock:
                try:
                    self._one(sock)
                except (OSError, EOFError):
                    pass

    def _one(self, sock):
        sock.settimeout(30)
        head = b""
        while b"\r\n\r\n" not in head:
            head += _exactly(sock, 1)
        if head.split(b" ")[:2] != [b"CONNECT", f"{self.name}:443".encode()]:
            sock.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
            return
        with socket.create_connection(self.address, timeout=30) as site:
            sock.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            threading.Thread(target=self._back, args=(site, sock), daemon=True).start()
            while True:
                kind, _, _, *size = header = _exactly(sock, 5)
                body = _exactly(sock, int.from_bytes(bytes(size), "big"))
                if kind in (HANDSHAKE, CHANGE):
                    site.sendall(header + body)
                    continue
                self.went_on = kind == DATA and len(body) != AN_ALERT
                site.shutdown(socket.SHUT_RDWR)     # the thread below still reads it
                return

    def _back(self, site, sock):
        try:
            while data := site.recv(65536):
                self.answered = True
                sock.sendall(data)
        except OSError:
            pass


def own_site(folder):
    """A TLS server with a certificate of its own making: ``(address, certificate file)``."""
    key, pem = os.path.join(folder, "key.pem"), os.path.join(folder, "cert.pem")
    conf = os.path.join(folder, "openssl.cnf")
    with open(conf, "w", encoding="utf-8") as f:
        f.write(f"[req]\ndistinguished_name=n\nx509_extensions=e\nprompt=no\n[n]\nCN={OWN}\n[e]\nsubjectAltName=DNS:{OWN}\n"
                "basicConstraints=critical,CA:TRUE\nsubjectKeyIdentifier=hash\nextendedKeyUsage=serverAuth\n")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-config", conf, "-keyout", key, "-out", pem],
                   check=True, capture_output=True, timeout=60)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pem, key)
    listener = socket.create_server(("127.0.0.1", 0))

    def serve():
        while True:
            raw, _ = listener.accept()
            raw.settimeout(30)
            try:
                with context.wrap_socket(raw, server_side=True) as sock:
                    sock.recv(1)
            except OSError:
                raw.close()
    threading.Thread(target=serve, daemon=True).start()
    return listener.getsockname(), pem


def look(program, name, address, *more):
    """``(verdict, what the program said)``."""
    relay = Relay(name, address)
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("SSL_CERT_FILE", "SSL_CERT_DIR", "NO_PROXY")}
    try:
        done = subprocess.run([program, "agent", "check", f"https://{name}", PROMPT, "--proxy", relay.url, *more],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env)
    finally:
        relay.listener.close()
    said = re.sub(r"\s+", " ", done.stdout + " " + done.stderr).strip()
    if "is not trusted here" in said:
        return REFUSED, said
    return (ACCEPTED if relay.answered and relay.went_on else UNKNOWN), said


def this_python(site):
    """Where the Python that runs this looks for root certificates, what is there, and whether its own check takes the site."""
    paths = ssl.get_default_verify_paths()
    print(f"{platform.platform()}, Python {platform.python_version()}, {ssl.OPENSSL_VERSION}\n    {sys.executable}\n    {paths}")
    for path in (paths.openssl_cafile, paths.openssl_capath):
        there = f"a folder with {len(os.listdir(path))} entries" if os.path.isdir(path) else f"a file of {os.path.getsize(path)} bytes" if os.path.exists(path) else "not there"
        print(f"    {path}: {there}")
    context = ssl.create_default_context()
    try:
        with socket.create_connection((site, 443), timeout=30) as sock, context.wrap_socket(sock, server_hostname=site):
            said = "ACCEPTED"
    except OSError as error:
        said = f"NOT TRUSTED ({error})" if isinstance(error, ssl.SSLCertVerificationError) else f"NOT KNOWN ({error!r})"
    print(f"{platform.system()} {platform.machine()}: {site} by Python's own check, {context.cert_store_stats()['x509_ca']} authorities loaded: {said}", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("program")
    parser.add_argument("--site", default="github.com", help="a public https site that is no AnnZarro; empty: the controls alone")
    parser.add_argument("--this-python", action="store_true", help="say too what the Python that runs this finds")
    args = parser.parse_args(argv)
    if args.this_python:
        this_python(args.site)
    system = f"{platform.system()} {platform.machine()}"
    lines = []
    with tempfile.TemporaryDirectory() as folder:
        address, pem = own_site(folder)
        for what, right, call in (
                ("control: an unknown certificate", REFUSED, (OWN, address)),
                ("control: the same one with --ca", ACCEPTED, (OWN, address, "--ca", pem)),
                (f"the public site {args.site}", ACCEPTED, (args.site, (args.site, 443)))):
            if not call[0]:
                continue
            verdict, said = look(args.program, *call)
            lines.append(f"{system}: {what}: {verdict} ({'as it must be' if verdict == right else 'WRONG, it must be ' + right})")
            print(f"{lines[-1]}\n    the program said: {said[:600]}", flush=True)
            if verdict != right:
                print(f"::warning title=Certificates::{lines[-1]}", flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("### Certificates (recorded, no proof)\n\n" + "".join(f"- {line}\n" for line in lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
