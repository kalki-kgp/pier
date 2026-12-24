"""Run with: cd engine && .venv/bin/python -m unittest discover tests"""

import http.client
import json
import socket
import ssl
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from pierd import net
from pierd.cluster import plan_split
from pierd.link import Link, Tunnel
from pierd.pairing import Pairing
from pierd.server import Node, serve

GB = 10**9


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Split(unittest.TestCase):
    def plan(self, layers, gb, m1_free, m5_free):
        return plan_split(layers, gb * GB, [{"free": m1_free * GB, "budget": 12.7 * GB, "speed": 68},
                                            {"free": m5_free * GB, "budget": 26.8 * GB, "speed": 153}])

    def test_fast_mac_first(self):
        self.assertEqual(self.plan(48, 17.2, 10, 26.8), [1, 47])

    def test_busy_macs_share(self):
        split = self.plan(48, 17.2, 5, 15)
        self.assertEqual(sum(split), 48)
        self.assertGreater(split[0], 8)

    def test_a_shortfall_is_shared(self):
        # Seen for real: 4.4 GB and 7.2 GB free for a 17.2 GB model must not put it all on one Mac.
        m1, m5 = self.plan(48, 17.2, 4.4, 7.2)
        self.assertEqual(m1 + m5, 48)
        self.assertGreaterEqual(m1, 10)
        self.assertLess(m5, 39)
        self.assertEqual(sum(self.plan(48, 32.4, 1, 1)), 48)

    def test_too_big(self):
        with self.assertRaisesRegex(RuntimeError, "Too big"):
            self.plan(48, 45, 12, 26)


class Pair(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        self.a, self.b = Pairing("a", "Mac A", d / "a.json"), Pairing("b", "Mac B", d / "b.json")
        self.dir = d

    def send(self, path, body):
        return self.b.on_commit(body) if path.endswith("commit") else self.b.on_reveal(body)

    def test_same_code_and_key(self):
        code = self.a.start("b", "Mac B", self.send)
        self.assertEqual(code, self.b.snapshot()["code"])
        self.assertIsNone(self.a.key("b"))  # nothing is trusted until the person confirms
        self.a.confirm()
        self.b.confirm()
        self.assertEqual(self.a.key("b"), self.b.key("a"))
        self.assertEqual(Pairing("a", "Mac A", self.dir / "a.json").key("b"), self.b.key("a"))
        self.assertEqual((self.dir / "a.json").stat().st_mode & 0o777, 0o600)

    def test_changed_key_is_refused(self):
        def meddle(path, body):
            return self.send(path, {**body, "pub": hex(int(body["pub"], 16) + 1)} if "pub" in body else body)
        with self.assertRaisesRegex(RuntimeError, "check failed"):
            self.a.start("b", "Mac B", meddle)

    def test_confirm_needs_a_code(self):
        with self.assertRaises(RuntimeError):
            self.b.confirm()


class Encrypted(unittest.TestCase):
    def setUp(self):
        self.key, port = b"k" * 32, free_port()
        self.ring = socket.create_server(("127.0.0.1", 0))
        with mock.patch("pierd.link.PORT_OFFSET", 0):
            self.server = Link("b", port, lambda i: self.key if i in ("session:s", "pair:a") else None, self.handle)
            self.client = Link("a", free_port(), lambda i: None, None)
        self.server.start()
        self.peer = {"ip": "127.0.0.1", "port": port - 40, "info": {"name": "Mac B"}}
        self.closed = threading.Event()

    def handle(self, op, identity, msg):
        return {"port": self.ring.getsockname()[1]} if op == "ring" else {"echo": msg["x"]}

    def test_command(self):
        self.assertEqual(self.client.call(self.peer, self.key, {"op": "x", "x": 5})["echo"], 5)

    def test_wrong_key_and_stranger(self):
        with self.assertRaisesRegex(RuntimeError, "confirmed the pairing"):
            self.client.call(self.peer, b"w" * 32, {"op": "x", "x": 5})
        with self.assertRaises(ssl.SSLError):
            self.client.open(self.peer, "pair:nobody", self.key, {"op": "x", "x": 5})

    def test_tunnel_carries_bytes_and_reports_a_drop(self):
        t = Tunnel(self.client, lambda: self.peer, "s", self.key, 1, lambda why: self.closed.set())
        near = socket.create_connection(("127.0.0.1", t.port), 5)
        far, _ = self.ring.accept()
        blob = bytes(range(256)) * 8192
        threading.Thread(target=near.sendall, args=(blob,), daemon=True).start()
        got = b""
        while len(got) < len(blob):
            got += far.recv(1 << 20)
        self.assertEqual(got, blob)
        far.close()
        self.assertTrue(self.closed.wait(5))


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        runtime = mock.Mock(repo=None, state="idle")
        runtime.snapshot.return_value = {"state": "idle", "repo": None, "loaded_at": None}
        cls.port = free_port()
        cls.httpd = serve(Node("n", "Test", cls.port, runtime, None, Path(tempfile.mkdtemp()) / "p.json"))
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    def ask(self, method, path, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(method, path, body=b"{}" if method == "POST" else None, headers=headers)
        r = c.getresponse()
        return r.status, json.loads(r.read() or b"{}")

    def test_websites_are_kept_out(self):
        for origin in ("https://example.com", "null", "http://localhost:3000"):
            self.assertEqual(self.ask("POST", "/pier/unload", Origin=origin)[0], 403, origin)
        self.assertEqual(self.ask("GET", "/v1/models", Origin="https://example.com")[0], 403)
        self.assertEqual(self.ask("GET", "/v1/models", Host="evil.example.com")[0], 403)

    def test_apps_and_local_pages_work(self):
        self.assertEqual(self.ask("POST", "/pier/unload")[0], 200)
        self.assertEqual(self.ask("GET", "/v1/models", Origin="http://localhost:3000")[0], 200)
        self.assertEqual(self.ask("GET", "/v1/models", Host="my-mac.local:52500")[0], 200)


class Paths(unittest.TestCase):
    def test_a_dead_cable_falls_back(self):
        import ipaddress
        ifaces = {"en4": {"ip": "169.254.1.1", "net": ipaddress.ip_network("169.254.0.0/16"), "kind": "usb"},
                  "en0": {"ip": "192.168.1.2", "net": ipaddress.ip_network("192.168.1.0/24"), "kind": "wifi"}}

        def ms(ip, port, iface):
            if iface == "en4":
                raise TimeoutError
            return 5.0
        with mock.patch.object(net, "_connect_ms", ms):
            path = net.best_path(["169.254.9.9", "192.168.1.9"], 1, ifaces)
        self.assertEqual((path["link"], path["iface"]), ("wifi", "en0"))
        with mock.patch.object(net, "_connect_ms", lambda *a: 1.0):
            self.assertEqual(net.best_path(["192.168.1.9", "169.254.9.9"], 1, ifaces)["link"], "usb")


if __name__ == "__main__":
    unittest.main()
