"""The encrypted channel between paired Macs (TLS with the pairing key, on pierd's port + 40).

It carries the cluster commands (join, leave) and the ring connections MLX makes between ranks.
MLX only ever talks to 127.0.0.1; a Tunnel here takes its connection to the next Mac over the
path discovery picked. That keeps MLX's unauthenticated ring (which unpickles what it receives)
off the network.
"""

import json
import socket
import ssl
import sys
import threading
import time

from . import net

PORT_OFFSET = 40


def log(msg: str):
    print(f"link: {msg}", file=sys.stderr, flush=True)


def _context(side) -> ssl.SSLContext:
    ctx = ssl.SSLContext(side)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # the pre-shared key authenticates both ends
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers("ECDHE-PSK-CHACHA20-POLY1305:DHE-PSK-AES256-GCM-SHA384")
    return ctx


def _read_line(s) -> dict:
    buf = b""
    while not buf.endswith(b"\n"):
        c = s.recv(1)
        if not c:
            raise ConnectionError("The other Mac closed the connection")
        buf += c
        if len(buf) > 65536:
            raise ConnectionError("Message too long")
    return json.loads(buf)


def _send_line(s, obj):
    s.sendall(json.dumps(obj).encode() + b"\n")


class Link:
    """`keys(identity) -> bytes | None` looks up a pair key ("pair:<node id>") or the running
    cluster's key ("session:<id>"). `handle(op, identity, msg)` answers commands; for op "ring"
    it returns the local port to join the connection to."""

    def __init__(self, node_id: str, port: int, keys, handle):
        self.node_id, self.port, self.keys, self.handle = node_id, port + PORT_OFFSET, keys, handle

    def start(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", self.port))
        srv.listen(16)

        def loop():
            while True:
                c, addr = srv.accept()
                threading.Thread(target=self._serve, args=(c, addr), daemon=True).start()
        threading.Thread(target=loop, daemon=True).start()

    def _serve(self, raw, addr):
        who = {}

        def psk(identity):
            who["id"] = identity or ""
            # An unknown identity gets a random key, so the handshake fails like a wrong one.
            return self.keys(who["id"]) or ssl.RAND_bytes(32)
        try:
            raw.settimeout(10)
            raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            ctx = _context(ssl.PROTOCOL_TLS_SERVER)
            ctx.set_psk_server_callback(psk)
            s = ctx.wrap_socket(raw, server_side=True)
        except (OSError, ssl.SSLError) as e:
            log(f"refused {addr[0]}: {e}")
            raw.close()
            return
        try:
            msg = _read_line(s)
            try:
                result = self.handle(msg.get("op"), who["id"], msg)
            except Exception as e:
                _send_line(s, {"error": str(e)})
                return
            if msg.get("op") != "ring":
                _send_line(s, result or {"ok": True})
                return
            local = _until(lambda: net.connect("127.0.0.1", result["port"], None, 5), 60)
            _send_line(s, {"ok": True})
            _join(s, local, result.get("closed"))
            s = None
        except (OSError, ValueError) as e:
            log(f"{addr[0]}: {e}")
        finally:
            if s:
                s.close()

    def open(self, peer: dict, identity: str, key: bytes, msg: dict, timeout: float = 10):
        """Connects, sends one message and returns (socket, reply)."""
        raw = net.connect(peer["ip"], peer["port"] + PORT_OFFSET, peer.get("iface"), timeout)
        try:
            ctx = _context(ssl.PROTOCOL_TLS_CLIENT)
            ctx.set_psk_client_callback(lambda hint: (identity, key))
            s = ctx.wrap_socket(raw)
        except BaseException:
            raw.close()
            raise
        try:
            _send_line(s, msg)
            reply = _read_line(s)
            if reply.get("error"):
                raise RuntimeError(reply["error"])
            return s, reply
        except BaseException:
            s.close()
            raise

    def call(self, peer: dict, key: bytes, msg: dict, timeout: float = 10) -> dict:
        try:
            s, reply = self.open(peer, f"pair:{self.node_id}", key, msg, timeout)
        except ssl.SSLError as e:
            name = peer["info"]["name"]
            raise RuntimeError(f"{name} hasn't confirmed the pairing, or has removed it") from e
        s.close()
        return reply


class Tunnel:
    """A local port whose one connection comes out at the next rank's ring port."""

    def __init__(self, link: Link, find_peer, session: str, key: bytes, rank: int, closed):
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.stopped = False
        threading.Thread(target=self._run, args=(link, find_peer, session, key, rank, closed), daemon=True).start()

    def _run(self, link, find_peer, session, key, rank, closed):
        try:
            local, _ = self.srv.accept()
        except OSError:
            return
        try:
            def attempt():
                if self.stopped:
                    raise RuntimeError("stopped")
                return link.open(find_peer(), f"session:{session}", key, {"op": "ring", "rank": rank}, 70)[0]
            remote = _until(attempt, 120)
        except Exception as e:
            local.close()
            closed(f"Couldn't reach the next Mac: {e}")
            return
        _join(remote, local, closed)

    def close(self):
        self.stopped = True
        self.srv.close()


def _until(fn, seconds: float):
    end = time.time() + seconds
    while True:
        try:
            return fn()
        except OSError:
            if time.time() > end:
                raise
            time.sleep(0.25)


def _join(tls, plain, closed=None):
    """Copies both ways until either side closes. An SSLSocket allows one reader and one writer
    thread at a time, which is exactly what the two pumps are."""
    for s in (tls, plain):
        s.settimeout(None)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPALIVE, 5)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 3)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
    done = threading.Event()

    def pump(src, dst):
        buf = memoryview(bytearray(1 << 18))
        try:
            while n := src.recv_into(buf):
                dst.sendall(buf[:n])
        except OSError:
            pass
        if not done.is_set():
            done.set()
            for s in (tls, plain):
                try:
                    socket.socket.shutdown(s, socket.SHUT_RDWR)
                except OSError:
                    pass
            if closed:
                closed("Lost the connection to the other Mac")
    a = threading.Thread(target=pump, args=(tls, plain), daemon=True)
    a.start()
    pump(plain, tls)
    a.join(5)
    tls.close()
    plain.close()
