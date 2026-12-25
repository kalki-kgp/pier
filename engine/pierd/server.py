"""HTTP: the OpenAI-compatible API (/v1/*) for anyone on the network, and the control API
(/pier/*) the app uses. Anything that changes state only answers to this Mac."""

import contextlib
import http.client
import ipaddress
import json
import re
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import LINK_VERSION, VERSION, hardware, models, net, qwen4
from .chat import ChatHandler
from .cluster import SHARD_HTTP, Cluster
from .link import Link
from .pairing import Pairing

STARTED = time.time()
HAS_TEXT = re.compile(rb'^data: .*"(?:content|reasoning)": ?"[^"]')
COUNT = re.compile(rb'"completion_tokens": ?(\d+)')
PASSED_ON = "X-Pier-Passed-On"  # so two idle Macs can't send a request back and forth


class Node:
    def __init__(self, node_id: str, name: str | None, port: int, runtime, discovery, pairs_path):
        self.id, self.port = node_id, port
        self.name_override = name
        self.runtime, self.discovery = runtime, discovery
        self.pairing = Pairing(node_id, name or hardware.static_info()["name"], pairs_path)
        self.cluster = Cluster(node_id, port)
        self.link = Link(node_id, port, self._link_key, self._link_op)
        self.cluster.link, self.cluster.peers = self.link, self.peers
        self.cluster.pair_key = self.pairing.key
        self.theirs: dict[str, tuple[float, list]] = {}  # paired Mac's id -> when asked, its models
        self.getting: dict[str, set] = {}    # paired Mac's id -> what it was downloading a moment ago
        self.asked: str | None = None        # the paired Mac this one last asked to serve something

    def peers(self) -> list[dict]:
        found = self.discovery.snapshot() if self.discovery else []
        return [{**p, "paired": p["id"] in self.pairing.keys} for p in found]

    def partners(self) -> list[dict]:
        return [p for p in self.peers() if p.get("reachable") and p["paired"]]

    def wait_for_partners(self, seconds: float = 10) -> list[dict]:
        """The same, but a paired Mac whose Pier has only just started gets a moment to show up. Right after
        this one starts it waits for all of them, or a split would leave out the Mac that shows up second."""
        until, everyone = time.time() + seconds, STARTED + seconds
        while len(found := self.partners()) < len(self.pairing.keys) and time.time() < (everyone if found else until):
            time.sleep(0.3)
        return found

    def _absent(self) -> str:
        """The paired Macs that aren't there, for a message."""
        names = [k.get("name") or "the other Mac" for k in self.pairing.keys.values()]
        return f"{' and '.join(names)} {'is' if len(names) == 1 else 'are'}n't answering. Open Pier there and try again"

    def ask(self, peer: dict, op: str, timeout: float = 60, **more) -> dict:
        return self.link.call(peer, self.pairing.key(peer["id"]), {"op": op, **more}, timeout)

    # ---- models here and on the paired Macs
    def models(self) -> list[dict]:
        """Every model these Macs can serve. A paired Mac's own ones carry `on`, its name; its list
        is asked for in the background, so a slow Mac never holds up the app."""
        mine = models.list_local()
        have, out = {m["repo"] for m in mine}, mine
        for p in self.partners():
            asked, theirs = self.theirs.get(p["id"], (0, []))
            before, now = self.getting.get(p["id"], set()), {d["repo"] for d in p["info"].get("downloads") or []}
            self.getting[p["id"]] = now
            if time.time() - asked > 10 or before - now:  # a download over there has just ended
                self.theirs[p["id"]] = (time.time(), theirs)
                threading.Thread(target=self._ask_models, args=(p,), daemon=True).start()
            for m in theirs:
                if m["repo"] not in have:
                    have.add(m["repo"])
                    out.append({**m, "on": p["info"]["name"], "on_id": p["id"], "kept_bytes": qwen4.kept_bytes(m["repo"])})
        return out

    def _ask_models(self, peer: dict):
        try:
            self.theirs[peer["id"]] = (time.time(), self.ask(peer, "models", 10)["models"])
        except Exception:
            pass  # an older Pier, or not there right now

    def macs(self) -> list[dict]:
        """This Mac and the paired ones, as models.place wants them."""
        mine = hardware.static_info()
        return [{"id": self.id, "name": self.name_override or mine["name"], "budget": hardware.gpu_budget_bytes(),
                 "speed": hardware.bandwidth(mine["chip"])}] + \
               [{"id": p["id"], "name": p["info"]["name"], "budget": p["info"]["gpu_budget_bytes"],
                 "speed": hardware.bandwidth(p["info"]["chip"])} for p in self.partners() if p["link"] != "same"]

    def on_mac(self, mac: str | None, op: str, repo: str):
        """Download, cancel or delete a model: here, or on the paired Mac with this id."""
        models.checked(repo)
        if mac and mac != self.id:
            peer = next((p for p in self.partners() if p["id"] == mac), None)
            if not peer:
                raise LookupError("That Mac isn't here right now")
            self.ask(peer, op, 20, repo=repo)
            self.theirs.pop(mac, None)
            self.discovery.refresh(peer)
        elif op == "download":
            models.downloads.start(repo)
        elif op == "cancel":
            models.downloads.cancel(repo)
            models.dismiss_failed(repo)
        else:
            rt = self.status()["runtime"]
            if rt["repo"] == repo and rt["state"] in ("ready", "loading"):
                raise ValueError("Stop it first")
            models.delete(repo)

    def load(self, repo: str, spread: bool = False):
        """Serve this model the best way these Macs can. `spread`: across Macs even if one would do."""
        def find():
            return next((m for m in self.models() if m["repo"] == repo), None)
        found = find()
        if not found:                        # it may be on a paired Mac that hasn't told us yet
            for p in (near := self.wait_for_partners()):
                self._ask_models(p)
            found = find()
            if not found and self.pairing.keys and not near:
                raise LookupError(f"This model isn't on this Mac, and {self._absent()}")
        if not found:
            raise LookupError(f"{repo} isn't downloaded")
        before, self.asked = self.asked, found.get("on_id")
        if before and before != self.asked:  # this replaces what this Mac had started over there
            if peer := next((p for p in self.partners() if p["id"] == before), None):
                self.ask(peer, "stop", 20)
                self.discovery.refresh(peer)
        if self.asked:                       # the Mac that has it takes over from here
            peer = next(p for p in self.partners() if p["id"] == self.asked)
            self.cluster.stop()
            self.runtime.unload()
            self.ask(peer, "serve", repo=repo, spread=spread)
            self.discovery.refresh(peer)
            return
        together = spread or found["fit"] == "too_big" and (found["qwen4"] or found["splittable"])
        partners = self.wait_for_partners() if together else self.partners()
        if together and not partners and self.pairing.keys:
            raise RuntimeError(f"Too big for this Mac alone, and {self._absent()}" if not spread else f"Can't split it: {self._absent()}")
        if found["qwen4"]:
            self._free_memory()
            self.cluster.start_qwen4(repo, found["qwen4"], partners, spread)
        elif spread or together and partners:
            self._free_memory()
            self.cluster.start(repo, partners)
        elif found["fit"] == "too_big":
            raise ValueError("Too big for this Mac's memory")
        else:
            self.cluster.stop()
            self.runtime.load(repo)

    def _free_memory(self):
        self.runtime.unload()
        for _ in range(50):
            if self.runtime.repo is None:
                return
            time.sleep(0.1)

    def stop(self):
        """Stop what this Mac serves or helps with, or what a paired Mac serves when this one is idle."""
        who, self.asked = self.serving_elsewhere(), None
        try:
            if who:
                self.ask(who, "stop", 20)    # it tells its helpers, this Mac too if it is one
                self.discovery.refresh(who)
        finally:
            self.cluster.stop()
            self.runtime.unload()

    def serving_elsewhere(self) -> dict | None:
        """The paired Mac whose model this one offers too: the one it helps, or, when this Mac has
        nothing loaded itself, any that is serving (or has failed to, when this Mac asked it)."""
        if self.cluster.role == "member":
            return next((p for p in self.partners() if p["id"] == self.cluster.coordinator), None)
        if self.cluster.role or self.runtime.state != "idle":
            return None
        return next((p for p in self.partners() if p["link"] != "same" and p["info"].get("role") != "member"
                     and (state := (p["info"].get("serving") or {}).get("state"))
                     and (state in ("ready", "loading") or state == "error" and p["id"] == self.asked)), None)

    # ---- the encrypted link: who may connect, and what they may ask for
    def _link_key(self, identity: str) -> bytes | None:
        kind, _, rest = identity.partition(":")
        return self.pairing.key(rest) if kind == "pair" else self.cluster.session_key(identity)

    def _link_op(self, op: str, identity: str, msg: dict) -> dict | None:
        kind, _, who = identity.partition(":")
        if op == "ring" and kind == "session":
            return self.cluster.ring_port(identity, msg)
        if kind != "pair":
            raise RuntimeError("Not allowed")
        if op == "join":
            self.runtime.unload()
            self.cluster.join(who, msg)
        elif op == "leave":
            if self.cluster.coordinator == who:
                self.cluster.stop(notify=False)
        elif op == "models":
            return {"models": [{k: v for k, v in m.items() if k != "path"} for m in models.list_local()]}
        elif op == "serve":
            try:
                self.load(msg["repo"], bool(msg.get("spread")))
            except Exception as e:           # it is shown on the Mac that asked
                raise RuntimeError(str(e).replace("this Mac", self.pairing.name)) from e
        elif op == "stop":
            self.cluster.stop()
            self.runtime.unload()
        elif op in ("download", "cancel", "delete"):
            self.on_mac(None, op, msg["repo"])
        elif op != "ping":
            raise RuntimeError(f"Unknown request {op}")
        return None

    def info(self) -> dict:
        hw = dict(hardware.static_info())
        if self.name_override:
            hw["name"] = self.name_override
        rt = self.runtime
        cl = self.cluster.snapshot()
        return {
            "id": self.id, "port": self.port, "version": VERSION, "link_version": LINK_VERSION, **hw,
            "memory_used_bytes": hardware.memory_used_bytes(),
            "gpu_budget_bytes": hardware.gpu_budget_bytes(),
            "free_budget_bytes": hardware.free_budget_bytes(),
            "model": cl["repo"] if cl else rt.repo if rt.state == "ready" else None,
            "model_state": cl["state"] if cl else rt.state,
            "role": cl["role"] if cl else None,
            "layers": cl["layers"] if cl else None,
            "progress": cl["progress"] if cl else None,
            "disk_free_bytes": hardware.disk_free_bytes(),
            "downloads": models.downloads.snapshot(),
            "serving": self._serving(cl),
        }

    def _serving(self, cl: dict | None) -> dict:
        """The part of the runtime's figures that a paired Mac offering this model shows too."""
        rt = self.runtime.snapshot()
        if cl:
            rt = {**rt, "state": cl["state"], "error": cl["error"], "repo": cl["repo"],
                  "loaded_at": cl["loaded_at"], **self.cluster.stats}
        return {k: rt.get(k) for k in ("state", "error", "repo", "loaded_at", "active", "served", "tokens_out", "last_tps")}

    def status(self) -> dict:
        info = self.info()
        rt = self.runtime.snapshot()
        cl = self.cluster.snapshot()
        if cl and cl["role"] == "coordinator":
            # The split model is what this Mac serves; show it as the runtime.
            rt = {**rt, **info["serving"], "weights_bytes": 0, "last_prompt_tps": None}
        elsewhere = self.serving_elsewhere()
        if elsewhere:
            rt = {**rt, **elsewhere["info"]["serving"]}
        peers = self.peers()
        reachable = [p for p in peers if p.get("reachable")]
        # A node on this same Mac shares its RAM, so only other machines add to the pool.
        others = [p for p in reachable if p["link"] != "same"]
        cluster_mem = info["memory_bytes"] + sum(p["info"]["memory_bytes"] for p in others)
        cluster_used = info["memory_used_bytes"] + sum(p["info"]["memory_used_bytes"] for p in others)
        tb = info["thunderbolt"]
        return {
            "node": info,
            "server": {
                "port": self.port,
                "endpoint": f"http://{info['host']}:{self.port}/v1",
                "started_at": STARTED,
                "mode": cl["role"] if cl else "standalone",
                "on": elsewhere["info"]["name"] if elsewhere else None,
            },
            "split": cl,
            "runtime": rt,
            "hardware": {
                "thunderbolt_ports": len(tb),
                "thunderbolt_generation": max((p["generation"] or 0 for p in tb), default=0) or None,
                "rdma": hardware.rdma_state(),
                "disk_free_bytes": hardware.disk_free_bytes(),
            },
            "peers": peers,
            "unreachable": self.discovery.unreachable() if self.discovery else [],
            "cluster": {"nodes": 1 + len(reachable), "machines": 1 + len(others), "memory_bytes": cluster_mem,
                        "memory_used_bytes": cluster_used},
            "downloads": info["downloads"] + [{**d, "on": p["info"]["name"], "on_id": p["id"]} for p in others
                                              if p["paired"] for d in p["info"].get("downloads") or []],
            "pairing": self.pairing.snapshot(),
        }


def _hostname(netloc: str) -> str:
    host = netloc.rsplit("@", 1)[-1]
    return host[1:].split("]")[0] if host.startswith("[") else host.split(":")[0]


def _is_local_name(host: str) -> bool:
    if host == "localhost" or host.endswith((".local", ".localhost")) or (host and "." not in host and ":" not in host):
        return True
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return False


def make_handler(node: Node):
    class Handler(ChatHandler):
        # ---- plumbing
        def _web_blocked(self) -> bool:
            """Browsers let any website send requests to this Mac. Pages served from this Mac or
            the local network may use /v1; no page may use the control API. The Host check stops
            a website whose name has been pointed at a local address."""
            host = _hostname(self.headers.get("Host") or "")
            origin = self.headers.get("Origin")
            path = urlparse(self.path).path
            if _is_local_name(host) and (origin is None or
                                         (not path.startswith("/pier/") and _is_local_name(_hostname(urlparse(origin).netloc)))):
                return False
            data = json.dumps({"error": {"message": "Websites can't use Pier", "type": "forbidden"}}).encode()
            self.send_response(403)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)
            self.close_connection = True
            return True

        def _local(self) -> bool:
            return self.client_address[0] in ("127.0.0.1", "::1")

        def do_OPTIONS(self):
            if self._web_blocked():
                return
            self.send_response(204)
            self._cors()
            self.send_header("Access-Control-Allow-Headers", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Content-Length", "0")
            self.end_headers()

        # ---- routes
        def do_GET(self):
            if self._web_blocked():
                return
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if url.path == "/pier/info":
                    return self._json(200, node.info())
                if url.path == "/pier/status":
                    return self._json(200, node.status())
                if url.path == "/pier/models/local":
                    return self._json(200, node.models())
                if url.path == "/pier/models/search":
                    return self._json(200, models.search(q.get("q", ""), node.macs()))
                if url.path in ("/v1/models", "/models"):
                    # Only what is being served. (mlx-lm's own list has every model on disk, and
                    # asking for one of those would swap the split model out.)
                    split = node.cluster.snapshot()
                    rt = split if split and split["role"] == "coordinator" else node.runtime.snapshot()
                    if elsewhere := node.serving_elsewhere():
                        rt = elsewhere["info"]["serving"]
                    data = [{"id": rt["repo"], "object": "model", "created": int(rt["loaded_at"] or 0),
                             "owned_by": "pier"}] if rt["state"] == "ready" else []
                    return self._json(200, {"object": "list", "data": data})
                self._error(404, f"No route {url.path}")
            except Exception as e:
                self._error(500, str(e), "server_error")

        def do_POST(self):
            if self._web_blocked():
                return
            path = urlparse(self.path).path
            try:
                body = self.body()
            except json.JSONDecodeError:
                return self._error(400, "Body is not JSON")
            try:
                if path in ("/v1/chat/completions", "/chat/completions", "/v1/completions"):
                    if node.cluster.role == "coordinator":
                        return self._to_shard(path, body)
                    if (peer := node.serving_elsewhere()) and not self.headers.get(PASSED_ON):
                        return self._to_peer(peer, path, body)
                    return self.chat(node.runtime, body)
                if not path.startswith("/pier/"):
                    return self._error(404, f"No route {path}")
                if path == "/pier/pair/commit":  # these two come from the Mac that wants to pair
                    return self._json(200, node.pairing.on_commit(body))
                if path == "/pier/pair/reveal":
                    return self._json(200, node.pairing.on_reveal(body))
                if not self._local():
                    return self._error(403, "Control API only answers to this Mac")
                repo = body.get("repo", "")
                if path == "/pier/pair/start":
                    peer = next((p for p in node.peers() if p["id"] == body.get("peer")), None)
                    if not peer:
                        return self._error(404, "That Mac isn't on the network")
                    code = node.pairing.start(peer["id"], peer["info"]["name"],
                                              lambda path, b: net.request(peer, "POST", path, b, timeout=10))
                    return self._json(200, {"code": code})
                if path in ("/pier/pair/confirm", "/pier/pair/cancel", "/pier/pair/forget"):
                    if path.endswith("confirm"):
                        node.pairing.confirm()
                    elif path.endswith("cancel"):
                        node.pairing.cancel()
                    else:
                        node.pairing.forget(body.get("peer", ""))
                    return self._json(200, {"ok": True})
                if path == "/pier/cluster/start":
                    node.load(repo, spread=True)
                elif path == "/pier/load":
                    node.load(repo)
                elif path in ("/pier/unload", "/pier/cluster/stop"):
                    node.stop()
                elif path in ("/pier/models/download", "/pier/models/cancel", "/pier/models/delete"):
                    node.on_mac(body.get("mac"), path.rsplit("/", 1)[1], repo)
                else:
                    return self._error(404, f"No route {path}")
                self._json(200, {"ok": True})
            except LookupError as e:
                self._error(404, str(e))
            except ValueError as e:
                self._error(409, str(e))
            except Exception as e:
                self._error(500, str(e), "server_error")

        # ---- passing requests on
        def _to_shard(self, path, body):
            """To this Mac's shard process, which runs the model."""
            cluster = node.cluster
            shard = cluster.shard
            if shard is None or shard.state != "ready":
                return self._error(503, f"The model stopped: {shard.error}" if shard and shard.state == "error"
                                   else "The model is still loading", "server_error")
            # A request must not be able to change what the Macs have loaded.
            body = {k: v for k, v in body.items() if k not in ("adapters", "draft_model")}
            body["model"] = shard.repo
            cluster.stats["active"] += 1
            try:
                self._pass_on(http.client.HTTPConnection("127.0.0.1", node.port + SHARD_HTTP, timeout=600),
                              path, body, cluster.stats, lambda: shard.error or "The model stopped while answering")
            finally:
                cluster.stats["active"] -= 1

        def _to_peer(self, peer, path, body):
            """To the paired Mac that serves the model, as any other client on the network would."""
            conn = http.client.HTTPConnection(peer["ip"], peer["port"], timeout=600)
            try:
                conn.sock = net.connect(peer["ip"], peer["port"], peer.get("iface"), 5)
            except OSError as e:
                return self._error(502, f"{peer['info']['name']} isn't answering: {e}", "server_error")
            conn.sock.settimeout(600)
            self._pass_on(conn, path, body, {}, lambda: f"Lost the connection to {peer['info']['name']}")

        def _pass_on(self, conn, path, body, stats, problem):
            sent = False
            try:
                conn.request("POST", path, body=json.dumps(body).encode(),
                             headers={"Content-Type": "application/json", PASSED_ON: "1"})
                resp = conn.getresponse()
                self.send_response(resp.status)
                for k, v in resp.getheaders():
                    if not k.lower().startswith("access-control-") and k.lower() not in (
                            "transfer-encoding", "connection", "content-length", "server", "date"):
                        self.send_header(k, v)
                self._cors()
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = sent = True
                chunks, tokens, first, last = 0, None, None, None
                whole = not body.get("stream") or resp.status != 200
                try:
                    while line := resp.readline():
                        self.wfile.write(line)
                        if line.startswith(b"data:"):
                            self.wfile.flush()
                            whole = whole or b"[DONE]" in line or line.startswith(b'data: {"error"')  # it says why itself
                        if HAS_TEXT.search(line):
                            chunks, last = chunks + 1, time.time()
                            first = first or last
                        if m := COUNT.search(line):  # one chunk can carry several words
                            tokens = int(m[1])
                except (ConnectionResetError, http.client.HTTPException):
                    pass
                if not whole:                # tell the client, or it would take this for the full answer
                    time.sleep(0.5)          # the reason arrives a moment after the connection drops
                    self.wfile.write(f"data: {json.dumps({'error': {'message': problem(), 'type': 'server_error'}})}\n\n".encode())
                    return
                tokens = tokens or chunks
                if resp.status == 200 and stats:
                    stats["served"] += 1
                    stats["tokens_out"] += tokens
                    if chunks > 4 and tokens > 8 and last > first:
                        stats["last_tps"] = (tokens - 1) / (last - first)
            except (OSError, http.client.HTTPException):  # also a shard that closed without a word
                if not sent:
                    time.sleep(0.5)                       # the reason arrives a moment after the connection drops
                    with contextlib.suppress(OSError):    # or it was the client who left
                        self._error(502, problem(), "server_error")
            finally:
                conn.close()

    return Handler


def serve(node: Node) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("0.0.0.0", node.port), make_handler(node))
    httpd.daemon_threads = True
    return httpd
