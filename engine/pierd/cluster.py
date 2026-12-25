"""Cluster mode: one model split across Macs by layers, in proportion to each Mac's memory.

The Mac that starts it is rank 0: it runs the last layers, samples, and serves /v1 (pierd
proxies to its shard). Every other Mac joins as a later rank and runs earlier layers. Each
rank is a `python -m pierd.shard` child process. They talk over mx.distributed's ring backend,
which only listens on 127.0.0.1; link.Tunnel carries each connection to the next Mac, encrypted.

Qwen4 has its own way of running (qwen4/): on one Mac when it fits, else on two that work in
parallel. It uses the same processes, session and tunnel, with `pierd.qwen4.worker` as the child.
"""

import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import LINK_VERSION, hardware, net, qwen4
from .link import Tunnel

# Ports on 127.0.0.1, counted from pierd's own (52500): the rank-0 server and each rank's ring end.
SHARD_HTTP = 10
RING = 20
HEADROOM = 1.15  # room for the KV cache and activations beyond the weights
LOG_DIR = Path.home() / "Library/Logs/Pier"


def plan_split(num_layers: int, weights_bytes: int, nodes: list[dict]) -> list[int]:
    """Layers per rank, in the order of `nodes` ({free, budget, speed}).

    Ranks take turns on every token, so the total time is lowest with as many layers as possible
    on the fastest Mac, within the memory that is free now; the others take what it can't hold.
    If the free memory doesn't add up to enough, the shortfall is shared out by how much more
    Metal allows each Mac, rather than landing on one of them."""
    per_layer = weights_bytes / num_layers * HEADROOM
    most = [int(n["budget"] / per_layer) for n in nodes]
    if sum(most) >= num_layers and min(most) >= 1:
        split, left = [1] * len(nodes), num_layers - len(nodes)  # every rank needs a layer
        for i in sorted(range(len(nodes)), key=lambda i: -nodes[i]["speed"]):
            more = max(0, min(int(nodes[i]["free"] / per_layer) - 1, most[i] - 1, left))
            split[i] += more
            left -= more
        room = [max(1, m - n) for m, n in zip(most, split)]
        while left > 0:
            i = max(range(len(nodes)), key=lambda i: (most[i] - split[i]) / room[i])
            split[i] += 1
            left -= 1
        return split
    have = sum(n["budget"] for n in nodes) / HEADROOM
    raise RuntimeError(f"Too big: it needs {weights_bytes / 1e9:.0f} GB and these Macs can hold {have / 1e9:.0f} GB")


EMPTY_STATS = {"active": 0, "served": 0, "tokens_out": 0, "last_tps": None}


class Shard:
    """A running shard process on this Mac, and what its log says."""

    def __init__(self, port: int, rank: int, next_port: int | None, split: list[int], repo: str, kind: str):
        self.rank, self.split, self.repo = rank, split, repo
        self.state, self.error, self.layers = "loading", None, None
        self.started = time.time()
        self.loaded_at = None
        self.progress = None  # {done, total} bytes while this Mac downloads its share
        self.hostfile = None
        env = {**os.environ, "MLX_RANK": str(rank), "PIER_SPLIT": json.dumps(split), "PIER_REPO": repo,
               "PIER_SHARD_PORT": str(port + SHARD_HTTP), "PYTHONUNBUFFERED": "1"}
        if kind == "qwen4":
            env.update(PIER_LISTEN=str(port + RING + rank), PIER_NEXT=str(next_port or ""))
        else:
            # Only this rank's own entry (where it listens) and the next one's (the tunnel) are used.
            hosts = [["127.0.0.1:1"] for _ in split]
            hosts[rank] = [f"127.0.0.1:{port + RING + rank}"]
            hosts[(rank + 1) % len(split)] = [f"127.0.0.1:{next_port}"]
            fd, self.hostfile = tempfile.mkstemp(prefix="pier-hosts-", suffix=".json")
            with os.fdopen(fd, "w") as f:
                json.dump(hosts, f)
            env["MLX_HOSTFILE"] = self.hostfile
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        self.log = open(LOG_DIR / f"shard-{port}-rank{rank}.log", "w")
        module = "pierd.qwen4.worker" if kind == "qwen4" else "pierd.shard"
        self.proc = subprocess.Popen([sys.executable, "-m", module], env=env,
                                     cwd=Path(__file__).resolve().parent.parent,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        last = ""
        for line in self.proc.stdout:
            self.log.write(line)
            self.log.flush()
            m = re.search(r"rank \d+: layers (\d+)-(\d+)", line)
            if m:
                self.layers = [int(m.group(1)), int(m.group(2))]
                self.state, self.loaded_at = "ready", time.time()
            if m := re.search(r"rank \d+: download (\d+) of (\d+)", line):
                self.progress = {"done": int(m.group(1)), "total": int(m.group(2))}
                continue
            if re.search(r"\w+(Error|Exception):", line):
                last = line.strip()
        code = self.proc.wait()
        if self.state != "stopped":
            self.state = "error"
            self.error = last or "The model stopped unexpectedly" + (", maybe out of memory" if code == -9 else "")

    def stop(self):
        self.state = "stopped"
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.hostfile:
            Path(self.hostfile).unlink(missing_ok=True)

    def snapshot(self) -> dict:
        return {"rank": self.rank, "state": self.state, "error": self.error, "layers": self.layers,
                "repo": self.repo, "split": self.split, "loaded_at": self.loaded_at,
                "progress": self.progress if self.state == "loading" else None}


class Cluster:
    def __init__(self, node_id: str, port: int):
        self.node_id, self.port = node_id, port
        self.link = None                # set by server.Node
        self.peers = lambda: []         # live discovery snapshot, set by server.Node
        self.pair_key = lambda _id: None
        self.shard: Shard | None = None
        self.tunnel: Tunnel | None = None
        self.awake: subprocess.Popen | None = None
        self.role = None                # None | "coordinator" | "member"
        self.members: list[dict] = []   # coordinator only: the peers it enlisted
        self.coordinator: str | None = None
        self.session: tuple[str, bytes] | None = None
        self.stats = dict(EMPTY_STATS)
        self.lock = threading.RLock()

    # ---- coordinator side

    def start_qwen4(self, repo: str, need: dict, peers: list[dict], spread: bool = False):
        """On this Mac alone when the model fits, else with one paired Mac: the best connected one that has
        the room, and of those the one with most to offer."""
        helpers = sorted((p for p in peers if p["link"] != "same"),
                         key=lambda p: (net.RANK[p["link"]], -p["info"]["free_budget_bytes"]))
        self.stop()                          # what runs now gives its memory back first
        me = {"free": hardware.free_budget_bytes(), "budget": hardware.gpu_budget_bytes(),
              "speed": hardware.bandwidth(hardware.static_info()["chip"])}
        problem = None
        for helper in helpers or [None]:
            try:
                take = qwen4.plan(need, me, helper and {
                    "free": helper["info"]["free_budget_bytes"], "budget": helper["info"]["gpu_budget_bytes"],
                    "speed": hardware.bandwidth(helper["info"]["chip"])}, spread)
                break
            except RuntimeError as e:        # too big for these two
                problem = problem or e
        else:
            raise problem
        self._enlist(repo, [helper] if take else [], [need["layers"] - take, take] if take else [need["layers"]], "qwen4")

    def start(self, repo: str, peers: list[dict]):
        from huggingface_hub import HfApi, hf_hub_download

        if not peers:
            raise RuntimeError("No paired Macs to split across")
        with open(hf_hub_download(repo, "config.json")) as f:
            cfg = json.load(f)
        cfg = cfg.get("text_config", cfg)
        num_layers = cfg["num_hidden_layers"]
        self.stop()
        weights = sum(f.size or 0 for f in HfApi().model_info(repo, files_metadata=True).siblings
                      if f.rfilename.endswith(".safetensors"))
        me = hardware.static_info()
        split = plan_split(num_layers, weights, [
            {"free": hardware.free_budget_bytes(), "budget": hardware.gpu_budget_bytes(),
             "speed": hardware.bandwidth(me["chip"])},
            *({"free": p["info"]["free_budget_bytes"], "budget": p["info"]["gpu_budget_bytes"],
               "speed": hardware.bandwidth(p["info"]["chip"])} for p in peers)])
        self._enlist(repo, peers, split, "ring")

    def _enlist(self, repo: str, peers: list[dict], split: list[int], kind: str):
        """Starts this Mac's part as rank 0 and asks each peer to start its own."""
        for p in peers:
            if p["info"].get("link_version") != LINK_VERSION:
                raise RuntimeError(f"{p['info']['name']} has another version of Pier. Update Pier on both Macs, then play it again")
        session, key = secrets.token_hex(8), secrets.token_bytes(32)
        ring = [self.node_id] + [p["id"] for p in peers]
        with self.lock:
            self.role, self.session, self.stats = "coordinator", (session, key), dict(EMPTY_STATS)
            try:
                for rank, peer in enumerate(peers, start=1):
                    self.link.call(peer, self.pair_key(peer["id"]),
                                   {"op": "join", "rank": rank, "ring": ring, "split": split, "repo": repo,
                                    "session": session, "key": key.hex(), "kind": kind}, timeout=30)
                    self.members.append({**peer, "rank": rank, "layers_count": split[rank]})
                self._run(0, ring, split, repo, kind)
            except Exception:
                self.stop()
                raise

    # ---- member side

    def join(self, coordinator: str, msg: dict):
        self.stop(notify=False)
        with self.lock:
            self.role, self.coordinator = "member", coordinator
            self.session = (msg["session"], bytes.fromhex(msg["key"]))
            self._run(int(msg["rank"]), msg["ring"], msg["split"], msg["repo"], msg.get("kind", "ring"))

    # ---- both

    def _run(self, rank: int, ring: list[str], split: list[int], repo: str, kind: str):
        nxt = (rank + 1) % len(ring)
        session, key = self.session

        def find():
            peer = next((p for p in self.peers() if p["id"] == ring[nxt] and p.get("reachable")), None)
            if not peer:
                raise ConnectionError("The next Mac isn't answering")
            return peer
        if kind == "ring" or nxt > rank:     # a Qwen4 helper only answers
            self.tunnel = Tunnel(self.link, find, session, key, nxt, lambda why: self.lost(session, why))
        self.shard = Shard(self.port, rank, self.tunnel and self.tunnel.port, split, repo, kind)
        # Stay awake while serving, lid open; goes away with the shard process.
        self.awake = subprocess.Popen(["caffeinate", "-i", "-s", "-w", str(self.shard.proc.pid)])

    def ring_port(self, session_identity: str, msg: dict) -> dict:
        """A ring connection from the previous rank arrived: which local port it goes to."""
        with self.lock:
            if not self.session or session_identity != f"session:{self.session[0]}" or not self.shard \
                    or msg.get("rank") != self.shard.rank:
                raise RuntimeError("Not part of this split")
            session = self.session[0]
            return {"port": self.port + RING + self.shard.rank, "closed": lambda why: self.lost(session, why)}

    def session_key(self, identity: str) -> bytes | None:
        s = self.session
        return s[1] if s and identity == f"session:{s[0]}" else None

    def lost(self, session: str, why: str):
        """A connection between ranks dropped. MLX would wait forever, so end the split here,
        keeping the reason on show."""
        with self.lock:
            if not self.session or self.session[0] != session or not self.shard or self.shard.state == "stopped":
                return
            shard, error = self.shard, self.shard.error or why
        shard.stop()
        shard.state, shard.error = "error", error

    def stop(self, notify: bool = True):
        with self.lock:
            shard, tunnel, members = self.shard, self.tunnel, self.members
            notify = notify and self.role == "coordinator"
            self.shard = self.tunnel = self.role = self.coordinator = self.session = None
            self.members = []
        if shard:
            shard.stop()
        if tunnel:
            tunnel.close()
        if notify:
            for m in members:
                try:
                    self.link.call(m, self.pair_key(m["id"]), {"op": "leave"}, timeout=5)
                except Exception:
                    pass  # it ends by itself when the ring connection closes

    def snapshot(self) -> dict | None:
        shard = self.shard
        if not shard:
            return None
        return {"role": self.role, **shard.snapshot(),
                "members": [{"id": m["id"], "rank": m["rank"]} for m in self.members]}
