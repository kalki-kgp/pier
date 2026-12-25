"""Bonjour: advertise this node as _pier._tcp and keep a live list of the other nodes, with the
best working path to each one (cable, Ethernet, Wi-Fi, or the same Mac)."""

import re
import sys
import threading
import time

from . import net
from .bonjour import Bonjour

SERVICE = "_pier._tcp"
PATH_EVERY = 10  # seconds between looking for a better path to a peer that already works


class Discovery:
    def __init__(self, node_id: str, name: str, port: int):
        self.node_id = node_id
        self.peers: dict[str, dict] = {}   # service name → peer
        self.lock = threading.Lock()
        self.ifaces: dict[str, dict] = {}
        self.stopped = False
        safe = re.sub(r"[^A-Za-z0-9 -]", "", name)[:40] or "Mac"
        self.bonjour = Bonjour(SERVICE, f"{safe} {node_id[:6]}", port, node_id, self._found, self._lost)

    def start(self):
        self.ifaces = net.interfaces()
        self.bonjour.start()
        threading.Thread(target=self._poll, daemon=True).start()

    def stop(self):
        self.stopped = True
        self.bonjour.stop()

    def _found(self, name: str, peer_id: str, port: int, ips: list[str]):
        if peer_id == self.node_id:
            return
        with self.lock:
            prev = self.peers.get(name, {})
            moved = prev.get("ips") != ips or prev.get("port") != port
            self.peers[name] = {**prev, "id": peer_id, "ips": ips, "port": port, "gone": False,
                                "path_at": 0 if moved else prev.get("path_at", 0)}

    def _lost(self, name: str):
        # Bonjour can drop a Mac for a moment when a cable changes; _poll removes it only once it
        # has stopped answering too.
        with self.lock:
            if name in self.peers:
                self.peers[name]["gone"] = True

    def _poll(self):
        """Keep each peer's path and card info fresh."""
        while not self.stopped:
            try:
                now = net.interfaces()
                if now != self.ifaces:  # a cable or network came or went: look for paths again
                    self.ifaces = now
                    with self.lock:
                        for p in self.peers.values():
                            p["path_at"] = 0
            except Exception as e:
                print(f"discovery: {e}", file=sys.stderr, flush=True)
            with self.lock:
                items = [(n, dict(p)) for n, p in self.peers.items()]
            for name, peer in items:
                new = {}
                try:
                    if time.time() - peer.get("path_at", 0) > PATH_EVERY or not peer.get("reachable"):
                        path = net.best_path(peer["ips"], peer["port"], self.ifaces)
                        new.update(path, path_at=time.time())
                    new["info"] = net.request({**peer, **new}, "GET", "/pier/info", timeout=3)
                    new.update(seen=time.time(), reachable=True, error=None)
                except Exception as e:
                    new.update(reachable=False, path_at=0, error=str(e))
                    if str(e) != peer.get("error"):
                        print(f"discovery: {name}: {e}", file=sys.stderr, flush=True)
                with self.lock:
                    if name in self.peers:
                        self.peers[name].update(new)
                        if self.peers[name].get("gone") and not new["reachable"]:
                            del self.peers[name]
            time.sleep(2)

    def refresh(self, peer: dict):
        """Ask one Mac how it is now, after telling it to do something."""
        try:
            info = net.request(peer, "GET", "/pier/info", timeout=3)
        except Exception:
            return  # _poll will notice
        with self.lock:
            for p in self.peers.values():
                if p["id"] == peer["id"]:
                    p["info"] = info

    def unreachable(self) -> list[dict]:
        """Macs Bonjour sees that have never answered, and why."""
        with self.lock:
            return [{"id": p["id"], "name": n.rsplit(" ", 1)[0], "error": p["error"]}
                    for n, p in self.peers.items() if "info" not in p and p.get("error")]

    def snapshot(self) -> list[dict]:
        with self.lock:
            return [{k: v for k, v in p.items() if k not in ("path_at", "gone")}
                    for p in self.peers.values() if "info" in p and "ip" in p]

