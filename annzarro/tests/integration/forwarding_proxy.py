"""A reverse proxy in front of a real server, for tests: it ends the visitor's TLS and sends the headers that the nginx of
docs/deployment/lab-server.md sends. Each request is passed on over a connection of its own."""
import http.client
import ssl
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOP_BY_HOP = {"connection", "keep-alive", "transfer-encoding", "content-length", "host"}


def make_pem(folder):
    """A certificate for 127.0.0.1 with its key, as (cert file, key file)."""
    cert, key = folder / "cert.pem", folder / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=127.0.0.1",
                    "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True, timeout=60)
    return str(cert), str(key)


def trusting(cert):
    """A TLS context that takes ``cert``."""
    return ssl.create_default_context(cafile=cert)


class ForwardingProxy:
    """Listens on 127.0.0.1:``port`` (over TLS with ``pem``) and passes every request to ``upstream``, a port of this computer, there over
    TLS with ``upstream_cert``."""

    def __init__(self, upstream, pem=None, upstream_cert=None):
        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _pass_on(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else None
                headers = {}
                for name, value in self.headers.items():
                    if name.lower() not in HOP_BY_HOP:
                        headers[name] = value
                # proxy_set_header replaces what the visitor sent; only X-Forwarded-For keeps it, in front of the visitor's address
                headers = {n: v for n, v in headers.items() if not n.lower().startswith("x-forwarded-")}
                said = self.headers.get("X-Forwarded-For")
                headers["X-Forwarded-For"] = f"{said}, {self.client_address[0]}" if said else self.client_address[0]
                headers["X-Forwarded-Proto"] = "https" if pem else "http"
                headers["X-Forwarded-Host"] = self.headers.get("Host", "")
                if upstream_cert:
                    onward = http.client.HTTPSConnection("127.0.0.1", upstream, timeout=30, context=trusting(upstream_cert))
                else:
                    onward = http.client.HTTPConnection("127.0.0.1", upstream, timeout=30)
                try:
                    onward.request(self.command, self.path, body=body, headers=headers)
                    answer = onward.getresponse()
                    content = answer.read()
                finally:
                    onward.close()
                self.send_response(answer.status)
                for name, value in answer.getheaders():
                    if name.lower() not in HOP_BY_HOP:
                        self.send_header(name, value)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            do_GET = do_POST = _pass_on

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        if pem:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(*pem)
            self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Visitor:
    """Somebody with an address (``address``, of this computer) and a browser's cookies."""

    def __init__(self, port, cert=None, address="127.0.0.1"):
        self.port, self.cert, self.address, self.cookies = port, cert, address, {}
        self.origin = f"{'https' if cert else 'http'}://127.0.0.1:{port}"

    def ask(self, method, path, form=None, headers=None):
        """(status, headers as a list of pairs, text)."""
        from http.cookies import SimpleCookie
        from urllib.parse import urlencode
        kind, more = (http.client.HTTPSConnection, {"context": trusting(self.cert)}) if self.cert else (http.client.HTTPConnection, {})
        link = kind("127.0.0.1", self.port, timeout=30, source_address=(self.address, 0), **more)
        sent = {"Cookie": "; ".join(f"{k}={v}" for k, v in self.cookies.items())} if self.cookies else {}
        if method == "POST":
            sent.update({"Origin": self.origin, "Content-Type": "application/x-www-form-urlencoded"})
        try:
            link.request(method, path, body=urlencode(form) if form else None, headers={**sent, **(headers or {})})
            answer = link.getresponse()
            text = answer.read().decode("utf-8", "replace")
        finally:
            link.close()
        for name, value in answer.getheaders():
            if name.lower() == "set-cookie":
                self.cookies.update({k: m.value for k, m in SimpleCookie(value).items()})
        return answer.status, answer.getheaders(), text

    def sign_in(self, password, headers=None):
        """The sign-in page, then its form. The status is 302 when the password was taken."""
        import re
        page = self.ask("GET", "/login", headers=headers)[2]
        token = re.search(r'name="login_csrf"[^>]*value="([^"]+)"', page).group(1)
        return self.ask("POST", "/login", {"username": "alice", "password": password, "login_csrf": token}, headers)
