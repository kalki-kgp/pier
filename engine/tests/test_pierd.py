"""Run with: cd engine && .venv/bin/python -m unittest discover tests"""

import http.client
import json
import socket
import ssl
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from pierd import models, net, qwen4
from pierd.cluster import plan_split
from pierd.link import Link, Tunnel
from pierd.pairing import Pairing
from pierd.runtime import Stream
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


class FakeRuntime:
    """Says the same few words to every question."""

    def __init__(self):
        self.repo, self.state = None, "idle"

    def snapshot(self):
        return {"state": self.state, "error": None, "repo": self.repo, "loaded_at": 1.0, "active": 0, "served": 3,
                "tokens_out": 0, "last_tps": 12.5}

    def load(self, repo):
        self.repo, self.state = repo, "ready"

    def unload(self):
        self.repo, self.state = None, "idle"

    def generate(self, messages, params):
        s = Stream()
        for w in ("Hello ", "from ", "B"):
            s.put(w)
        s.finish("stop", 4, 3)
        return s


class TwoNodes(unittest.TestCase):
    """Two pierds on this Mac that take each other for another Mac."""

    def setUp(self):
        d, self.nodes = Path(tempfile.mkdtemp()), []
        ports = [free_port(), free_port()]
        for me, port in zip("ab", ports):
            found = mock.Mock()
            found.unreachable.return_value = []
            node = Node(me, f"Mac {me.upper()}", port, FakeRuntime(), found, d / f"{me}.json")
            self.nodes.append(node)
        self.a, self.b = self.nodes
        for node, other in ((self.a, self.b), (self.b, self.a)):
            node.pairing.key = lambda _id: b"k" * 32
            node.cluster.pair_key = node.pairing.key
            node.peers = (lambda o: lambda: [{"id": o.id, "ip": "127.0.0.1", "port": o.port, "iface": None, "link": "usb",
                                              "reachable": True, "paired": True, "info": o.info()}])(other)
            node.cluster.peers = node.peers
            node.link.start()
            httpd = serve(node)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            self.addCleanup(httpd.server_close)
            self.addCleanup(httpd.shutdown)
        shelf = {self.a.port: [], self.b.port: [{"repo": "x/big", "fit": "fits", "splittable": False, "qwen4": None, "path": "/p"}]}
        self.shelf = shelf
        patch = mock.patch("pierd.models.list_local", lambda: list(shelf[self.asking]))
        self.asking = self.a.port
        patch.start()
        self.addCleanup(patch.stop)

    def ask(self, node, method, path, **body):
        c = http.client.HTTPConnection("127.0.0.1", node.port, timeout=10)
        c.request(method, path, json.dumps(body) if method == "POST" else None)
        r = c.getresponse()
        data = r.read().decode()
        return r.status, data if body.get("stream") else json.loads(data)

    def test_a_partner_that_has_just_started(self):
        big = {"repo": "x/both", "fit": "too_big", "splittable": True, "qwen4": None, "path": "/p"}
        self.shelf[self.a.port] = [big]
        peers, self.a.peers = self.a.peers, lambda: []
        self.a.pairing.keys = {"b": {"name": "Mac B"}}
        with mock.patch.object(self.a.cluster, "start") as start:
            threading.Timer(0.5, lambda: setattr(self.a, "peers", peers)).start()
            self.assertEqual(self.ask(self.a, "POST", "/pier/load", repo="x/both")[0], 200)
            self.assertEqual([p["id"] for p in start.call_args[0][1]], ["b"])
            self.a.peers = lambda: []        # and one that never comes
            with mock.patch.object(self.a, "wait_for_partners", lambda: []):
                said = self.ask(self.a, "POST", "/pier/load", repo="x/both")[1]["error"]["message"]
                self.assertEqual(said, "Too big for this Mac alone, and Mac B isn't answering. Open Pier there and try again")
                said = self.ask(self.a, "POST", "/pier/load", repo="x/far")[1]["error"]["message"]
                self.assertEqual(said, "This model isn't on this Mac, and Mac B isn't answering. Open Pier there and try again")
            self.assertEqual(start.call_count, 1)

    def test_a_model_on_the_other_mac(self):
        # Each Mac's own list, by who is being asked: the link thread of B answers for B.
        real = self.b._link_op

        def as_b(op, who, msg):
            self.asking = self.b.port
            try:
                return real(op, who, msg)
            finally:
                self.asking = self.a.port
        self.b.link.handle = as_b
        self.assertEqual(self.ask(self.a, "POST", "/pier/load", repo="x/none")[0], 404)
        self.assertEqual(self.ask(self.a, "POST", "/pier/load", repo="x/big"), (200, {"ok": True}))
        self.assertEqual((self.b.runtime.repo, self.a.runtime.repo), ("x/big", None))
        status = self.ask(self.a, "GET", "/pier/status")[1]
        self.assertEqual((status["runtime"]["state"], status["runtime"]["repo"], status["runtime"]["last_tps"], status["server"]["on"]),
                         ("ready", "x/big", 12.5, "Mac B"))
        cache = Path(tempfile.mkdtemp())
        with mock.patch("pierd.qwen4.CACHE", cache):   # layers of it that this Mac was sent
            (cache / "x-big" / "v1").mkdir(parents=True)
            (cache / "x-big" / "v1" / "layer.safetensors").write_bytes(b"12345")
            shown = [(m["repo"], m.get("on"), m.get("kept_bytes")) for m in self.ask(self.a, "GET", "/pier/models/local")[1]]
            self.assertEqual(shown, [("x/big", "Mac B", 5)])
            self.assertEqual(self.ask(self.a, "POST", "/pier/models/delete", repo="x/big")[0], 409)  # it is running
            self.a.asked, before = None, self.b.runtime.state
            self.b.runtime.state = "idle"
            self.assertEqual(self.ask(self.a, "POST", "/pier/models/delete", repo="x/big")[0], 200)
            self.b.runtime.state = before
            self.assertFalse((cache / "x-big").exists())
        self.assertEqual(self.ask(self.a, "GET", "/v1/models")[1]["data"][0]["id"], "x/big")
        say = {"messages": [{"role": "user", "content": "hi"}]}
        self.assertEqual(self.ask(self.a, "POST", "/v1/chat/completions", **say)[1]["choices"][0]["message"]["content"], "Hello from B")
        self.assertTrue(self.ask(self.a, "POST", "/v1/chat/completions", stream=True, **say)[1].rstrip().endswith("[DONE]"))
        self.assertEqual(self.ask(self.a, "POST", "/pier/unload")[0], 200)
        self.assertIsNone(self.b.runtime.repo)
        # Downloading, cancelling and deleting over there.
        with mock.patch("pierd.models.downloads") as here, mock.patch("pierd.models.delete") as gone:
            here.snapshot.return_value = [{"repo": "x/new", "state": "downloading"}]
            self.assertEqual(self.ask(self.a, "POST", "/pier/models/download", repo="x/new", mac=self.b.id)[0], 200)
            here.start.assert_called_once_with("x/new")
            shown = [(d["repo"], d.get("on")) for d in self.ask(self.a, "GET", "/pier/status")[1]["downloads"]]
            self.assertEqual(shown, [("x/new", None), ("x/new", "Mac B")])  # the fake is shared by both
            self.assertEqual(self.ask(self.a, "POST", "/pier/models/cancel", repo="x/new", mac=self.b.id)[0], 200)
            here.cancel.assert_called_once_with("x/new")
            self.assertEqual(self.ask(self.a, "POST", "/pier/models/delete", repo="x/big", mac=self.b.id)[0], 200)
            gone.assert_called_once_with("x/big")
            self.assertEqual(self.ask(self.a, "POST", "/pier/models/download", repo="x/new", mac="gone")[0], 404)
            self.assertEqual(self.ask(self.a, "POST", "/pier/models/delete", repo="..", mac=self.b.id)[0], 409)
        self.assertEqual(self.ask(self.a, "POST", "/v1/chat/completions", **say)[0], 503)

    def test_a_cut_answer_says_so(self):
        srv = socket.create_server(("127.0.0.1", 0))

        def half():
            c, _ = srv.accept()
            c.recv(65536)
            c.sendall(b'HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\ndata: {"choices": [{"delta": {"content": "Once"}}]}\n\n')
            c.close()
        threading.Thread(target=half, daemon=True).start()
        self.a.cluster.role = "coordinator"
        self.a.cluster.shard = mock.Mock(state="ready", repo="x/y", error="Lost the connection to the other Mac", split=[1, 1], rank=0)
        with mock.patch("pierd.server.SHARD_HTTP", srv.getsockname()[1] - self.a.port):
            got = self.ask(self.a, "POST", "/v1/chat/completions", stream=True, messages=[{"role": "user", "content": "hi"}])[1]
        self.assertIn("Once", got)
        self.assertIn('"error": {"message": "Lost the connection', got)
        self.assertEqual(got.count('"error"'), 1)

    def test_one_error_line_through_two_macs(self):
        srv = socket.create_server(("127.0.0.1", 0))

        def half():
            c, _ = srv.accept()
            c.recv(65536)
            c.sendall(b'HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\ndata: {"choices": [{"delta": {"content": "Once"}}]}\n\n'
                      b'data: {"error": {"message": "It ran out of memory", "type": "server_error"}}\n\n')
            c.close()
        threading.Thread(target=half, daemon=True).start()
        self.a.cluster.role = "coordinator"
        self.a.cluster.shard = mock.Mock(state="ready", repo="x/y", error="something else", split=[1, 1], rank=0)
        with mock.patch("pierd.server.SHARD_HTTP", srv.getsockname()[1] - self.a.port):
            got = self.ask(self.a, "POST", "/v1/chat/completions", stream=True, messages=[{"role": "user", "content": "hi"}])[1]
        self.assertEqual((got.count('"error"'), "ran out of memory" in got), (1, True))

    def test_a_shard_that_closes_without_a_word(self):
        srv = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(srv.close)

        def gone():
            for _ in range(2):
                c, _ = srv.accept()
                c.recv(65536)
                c.close()
        threading.Thread(target=gone, daemon=True).start()
        self.a.cluster.role = "coordinator"
        self.a.cluster.shard = mock.Mock(state="ready", repo="x/y", error="Lost the connection to the other Mac", split=[1, 1], rank=0)
        with mock.patch("pierd.server.SHARD_HTTP", srv.getsockname()[1] - self.a.port):
            for stream in (False, True):
                code, got = self.ask(self.a, "POST", "/v1/chat/completions", stream=stream, messages=[{"role": "user", "content": "hi"}])
                self.assertEqual((code, "Lost the connection" in str(got)), (502, True), stream)

    def test_waits_for_every_mac_only_after_a_start(self):
        one = self.a.peers()
        self.a.pairing.keys = {"b": {"name": "Mac B"}, "c": {"name": "Mac C"}}
        with mock.patch("pierd.server.STARTED", time.time() - 60):
            t = time.time()
            self.assertEqual(len(self.a.wait_for_partners(2)), 1)   # C is off, and that costs no time
            self.assertLess(time.time() - t, 0.3)
        with mock.patch("pierd.server.STARTED", time.time()):
            threading.Timer(0.5, lambda: setattr(self.a, "peers", lambda: one + [{**one[0], "id": "c"}])).start()
            self.assertEqual(len(self.a.wait_for_partners(5)), 2)

    def test_qwen4_takes_a_helper_with_room(self):
        def mac(id, link, gb):
            return {"id": id, "link": link, "info": {"chip": "Apple M1", "free_budget_bytes": gb * GB, "gpu_budget_bytes": gb * GB}}
        need = {"layers": 40, "layer_bytes": 0.76 * GB, "embed_bytes": 0.5 * GB, "head_bytes": 0.5 * GB}
        small, roomy, far = mac("s", "usb", 6), mac("r", "usb", 24), mac("f", "wifi", 24)
        with mock.patch.multiple("pierd.cluster.hardware", free_budget_bytes=lambda: 12 * GB, gpu_budget_bytes=lambda: 12 * GB), \
                mock.patch("pierd.cluster.qwen4.memory_bytes", lambda n: 31 * GB), mock.patch.object(self.a.cluster, "_enlist") as go:
            for peers, chosen in (([small, roomy], "r"), ([small, far], "f"), ([far, roomy, small], "r")):
                self.a.cluster.start_qwen4("x/q", need, peers)
                self.assertEqual([p["id"] for p in go.call_args[0][1]], [chosen])
            with self.assertRaisesRegex(RuntimeError, "Too big"):
                self.a.cluster.start_qwen4("x/q", need, [small, small])


class Catalog(unittest.TestCase):
    small = {"id": "a", "name": "Small", "budget": 12e9, "speed": 68}
    big = {"id": "b", "name": "Big", "budget": 26e9, "speed": 153}

    def test_where_a_model_goes(self):
        def go(gb, split=True, macs=(self.small, self.big)):
            p = models.place(gb and gb * 1e9, split, list(macs))
            return p["fit"], p["on"], p["best"]
        self.assertEqual(go(5), ("fits", None, "b"))              # both could; the fast one is better
        self.assertEqual(go(20), ("fits", "Big", "b"))
        self.assertEqual(go(25), ("tight", "Big", "b"))
        self.assertEqual(go(30), ("together", None, "b"))
        self.assertEqual(go(30, split=False), ("too_big", None, "a"))
        self.assertEqual(go(40), ("too_big", None, "a"))
        self.assertEqual(go(20, macs=(self.small,)), ("too_big", None, "a"))
        self.assertEqual(go(None)[0], "unknown")
        three = [self.small, {**self.small, "id": "c"}, {**self.small, "id": "d"}]
        self.assertEqual(models.place(31e9, True, three)["fit"], "together")
        self.assertEqual(models.place(31e9, True, three, most=2)["fit"], "too_big")   # Qwen4 uses two of them
        self.assertEqual(models.place(31e9, True, [*three, self.big], most=2), {"fit": "together", "on": None, "best": "b"})

    def test_only_real_names(self):
        """A name becomes part of a path that delete() removes."""
        for bad in ("", "..", "../..", "a/..", "a", "a/b/c", "/etc", "a/.b", None, "a b/c", "a/b\n"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                models.delete(bad)
        self.assertEqual(models.checked("AtomicChat/Qwen4-35B_v1.5"), "AtomicChat/Qwen4-35B_v1.5")

    def test_delete_frees_shared_files(self):
        """Two models with one big file in common, stored by the hub library's own code."""
        from huggingface_hub import scan_cache_dir
        from huggingface_hub.utils import _shared_blobs as store
        hub = Path(tempfile.mkdtemp()).resolve()
        with mock.patch.object(models, "HF_HUB_CACHE", str(hub)), \
                mock.patch.object(models, "scan_cache_dir", lambda: scan_cache_dir(hub)):
            for n, repo in enumerate(("x/one", "x/two")):
                folder = models._repo_dir(repo)
                snapshot = folder / "snapshots" / (str(n) * 40)
                (folder / "blobs").mkdir(parents=True)
                snapshot.mkdir(parents=True)
                for name, sha in (("common", "a" * 64), ("own", str(n) * 64)):
                    blob = folder / "blobs" / sha
                    if not store.try_link_from_shared_store(blob_path=str(blob), xet_hash=sha, cache_dir=hub, expected_size=9000):
                        blob.write_bytes(b"x" * 9000)
                        store.publish_blob_to_shared_store(blob_path=str(blob), xet_hash=sha, cache_dir=hub, expected_size=9000)
                    self.assertTrue(blob.is_symlink())
                    (snapshot / f"{name}.safetensors").symlink_to(f"../../blobs/{sha}")

            def kept():
                return sorted(f.name[0] for f in (hub / "blobs").glob("*/*") if len(f.name) == 64)
            self.assertEqual(kept(), ["0", "1", "a"])
            models.delete("x/none")          # not there: nothing happens
            models.delete("x/one")
            self.assertFalse(models._repo_dir("x/one").exists())
            self.assertEqual(kept(), ["1", "a"])
            self.assertTrue(all(f.exists() for f in models._repo_dir("x/two").glob("snapshots/*/*")))
            models.delete("x/two")
            self.assertEqual(kept(), [])

    def test_popular_shows_only_what_runs_here(self):
        rows = [{"repo": n, "memory_bytes": gb * 1e9, "splittable": False, "gated": g, "most_macs": None} for n, gb, g in (("a", 5, False), ("b", 90, False), ("c", 5, True))]
        with mock.patch.object(models, "_search_cache", {"|60": (time.time(), rows), "x|60": (time.time(), rows)}):
            self.assertEqual([r["repo"] for r in models.search("", [self.small])], ["a"])
            self.assertEqual([r["repo"] for r in models.search("x", [self.small])], ["a", "b", "c"])

    def test_download_counts_bytes_as_they_arrive(self):
        """Received and written bytes are two counts of the same thing, per model."""
        from pierd import download
        with mock.patch.object(download, "bars", []):
            for received, written in ((90, 40), (10, 25)):
                for n in (received, written):
                    download.Bar(unit="B", total=0, name="x").update(n)
            download.Bar(range(3), desc="Fetching 3 files")
            self.assertEqual(download.arrived(), 90 + 25)

    def test_download_waits_for_the_internet_and_survives_a_restart(self):
        d, kept, tries = models.Downloads(), Path(tempfile.mkdtemp()) / "downloads.json", []

        def fetch(repo, job):
            tries.append(json.loads(kept.read_text()))
            job["state"] = "downloading"
            if len(tries) < 3:
                raise RuntimeError("LocalEntryNotFoundError: Got: ConnectError: [Errno 8] nodename nor servname provided")
            job["state"] = "done"
        kept.write_text('["a/b"]')
        with mock.patch.object(d, "_fetch", fetch), mock.patch.object(models.time, "sleep", lambda s: threading.Event().wait(0.001)):
            d.carry_on(kept)
            for _ in range(500):
                if not d.active:
                    break
                threading.Event().wait(0.01)
        self.assertEqual((tries, d.active, kept.read_text()), ([["a/b"]] * 3, {}, "[]"))

        def refuse(repo, job):
            tries.append(1)
            raise RuntimeError("GatedRepoError: 403 Client Error")
        tries.clear()
        with mock.patch.object(d, "_fetch", refuse), mock.patch.object(models.time, "sleep", lambda s: threading.Event().wait(0.001)):
            d.start("a/b")
            threading.Event().wait(0.3)
        self.assertEqual((len(tries), d.active["a/b"]["state"], kept.read_text()), (1, "failed", "[]"))
        self.assertIn("accept their terms", d.active["a/b"]["error"])

    def test_half_written_files_go(self):
        d = Path(tempfile.mkdtemp())
        old, new, whole = d / "a.1.incomplete", d / "a.2.incomplete", d / "a"
        for f in (old, new, whole):
            f.write_text("x")
        os.utime(old, (0, 0))
        models._drop_halves([d])
        self.assertEqual(sorted(d.iterdir()), [whole, new])
        models._drop_halves([d], {new})
        self.assertEqual(sorted(d.iterdir()), [whole, new])
        models._drop_halves([d], set())
        self.assertEqual(sorted(d.iterdir()), [whole])

    def test_other_version_is_refused(self):
        from pierd.cluster import Cluster
        c = Cluster.__new__(Cluster)
        with self.assertRaisesRegex(RuntimeError, "Mini has another version of Pier"):
            c._enlist("a/b", [{"id": "1", "info": {"name": "Mini", "link_version": 1}}], [1, 1], "ring")

    def test_qwen4_need_from_its_config(self):
        """The two real ones: 46.7 and 31.3 GB on disk, 30.6 and 20.7 GB measured in memory."""
        text = {"ngram_vocab_size_base": 10_000_000, "ple_embed_dim": 2048}
        six = {"text_config": text, "quantization": {"bits": 4, "group_size": 64, "x.ngram_embedding.shards.0": {"bits": 6, "group_size": 64}}}
        four = {**text, "quantization": {"bits": 4, "group_size": 64}}
        self.assertAlmostEqual(qwen4.guess_memory(int(46.7e9), six) / 1e9, 30.6, delta=.5)
        self.assertAlmostEqual(qwen4.guess_memory(int(31.3e9), four) / 1e9, 20.7, delta=.5)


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
