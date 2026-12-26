"""Another computer for the helper, as far as one computer can show it: a network of its own (Linux, ``unshare -rn``), in which the ports of
AnnZarro belong to somebody else. The files are the same, as in a home folder that two computers share.

``python -m annzarro.tests.agent.bridge.second_network SPEC`` is the inside: it opens the ports, runs one command and says what became of it.
``SPEC`` is JSON: ``ports`` (port -> ``{"relay": the unix socket that leads to AnnZarro}`` or ``{"pem": a key of its own}`` or ``{}``, which
only listens), ``log`` (a folder), ``argv``, ``stdin``."""
import json
import os
import socket
import ssl
import subprocess
import sys
import threading
from pathlib import Path

UNSHARE = ("unshare", "-rn")


def why_not():
    """Why there can be no second network here, or None."""
    if sys.platform != "linux":
        return "a network of its own for one process needs Linux"
    try:
        done = subprocess.run([*UNSHARE, "true"], capture_output=True, text=True, encoding="utf-8", timeout=20)
    except OSError as error:
        return f"no unshare: {error}"
    return f"unshare -rn is refused here: {done.stderr.strip()}" if done.returncode else None


# ---- outside: the way to AnnZarro, and what was seen ----------------------------------------------------------------------------------------

def _pump(source, sink, log=None):
    try:
        while data := source.recv(65536):
            if log:
                with open(log, "ab") as out:
                    out.write(data)
            sink.sendall(data)
    except OSError:
        pass
    for sock in (source, sink):
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class WayIn:
    """A unix socket outside that leads to ``port`` of this computer: a network of its own does not close the file system."""

    def __init__(self, path, port):
        self.path, self.port, self.listener = str(path), port, socket.socket(socket.AF_UNIX)
        self.listener.bind(self.path)
        self.listener.listen()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                near, _ = self.listener.accept()
            except OSError:
                return
            try:
                far = socket.create_connection(("127.0.0.1", self.port))
            except OSError:
                near.close()
                continue
            for pair in ((near, far), (far, near)):
                threading.Thread(target=_pump, args=pair, daemon=True).start()

    def close(self):
        self.listener.close()


class Seen:
    """What whoever holds the ports has after one command. ``sent(port)``: the bytes of each connection, as its holder could read them."""

    def __init__(self, folder, done):
        self.folder, self.code, self.out, self.err = folder, done["code"], done["out"], done["err"]

    def _files(self, port, what):
        return [p.read_bytes() for p in sorted(self.folder.glob(f"{port}-*.{what}"))]

    def sent(self, port):
        return self._files(port, "sent")

    def answered(self, port):
        return self._files(port, "answered")

    def shaken(self, port):
        """How many TLS handshakes ended with a key of the holder's own."""
        return len(self._files(port, "shaken"))


def run(folder, ports, argv, env, stdin="", cwd=None):
    """One command in a network of its own, where ``ports`` are held as the module says."""
    folder.mkdir()
    spec = {"ports": {str(port): how for port, how in ports.items()}, "log": str(folder), "argv": argv, "stdin": stdin}
    done = subprocess.run([*UNSHARE, sys.executable, "-m", __name__, json.dumps(spec)], env=env, cwd=cwd, capture_output=True, text=True, encoding="utf-8", timeout=150)
    assert done.returncode == 0, done.stderr[-3000:]
    return Seen(folder, json.loads(done.stdout))


# ---- a stranger on a port: inside, and on this computer once AnnZarro is gone ------------------------------------------------------------------

class Holder:
    """Holds one port of loopback. Every connection has its own files in ``log``: ``sent`` is there from the first moment, so that a
    connection that brought nothing is seen too."""

    def __init__(self, port, how, log):
        self.port, self.how, self.log, self.count = port, how, Path(log), 0
        self.context = None
        if "pem" in how:
            self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.context.load_cert_chain(how["pem"])
        self.listener = socket.create_server(("127.0.0.1", port))
        self.at_work = []
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                near, _ = self.listener.accept()
            except OSError:
                return
            name = f"{self.port}-{self.count:03d}"
            self.count += 1
            (self.log / f"{name}.sent").touch()
            thread = threading.Thread(target=self._one, args=(near, name), daemon=True)
            self.at_work.append(thread)
            thread.start()

    def _one(self, near, name):
        sent = self.log / f"{name}.sent"
        if "relay" in self.how:
            far = socket.socket(socket.AF_UNIX)
            far.connect(self.how["relay"])
            back = threading.Thread(target=_pump, args=(far, near, self.log / f"{name}.answered"), daemon=True)
            back.start()
            _pump(near, far, sent)
            back.join(10)
            return
        near.settimeout(20)
        try:
            if self.context:
                near = self.context.wrap_socket(near, server_side=True)
                (self.log / f"{name}.shaken").touch()
            while data := near.recv(65536):
                with open(sent, "ab") as out:
                    out.write(data)
                if b"\r\n\r\n" in data:
                    near.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
        except OSError:
            pass
        finally:
            near.close()

    def close(self):
        self.listener.close()
        for thread in self.at_work:
            thread.join(25)


def _loopback_up():
    import fcntl
    import struct
    with socket.socket() as sock:
        fcntl.ioctl(sock, 0x8914, struct.pack("16sh", b"lo", 0x1 | 0x40))          # SIOCSIFFLAGS: IFF_UP | IFF_RUNNING


def _inside(spec):
    _loopback_up()
    holders = [Holder(int(port), how, spec["log"]) for port, how in spec["ports"].items()]
    done = subprocess.run(spec["argv"], input=spec["stdin"], capture_output=True, text=True, encoding="utf-8", timeout=120, env=os.environ)
    for holder in holders:
        holder.close()
    print(json.dumps({"code": done.returncode, "out": done.stdout, "err": done.stderr}))


if __name__ == "__main__":
    _inside(json.loads(sys.argv[1]))
