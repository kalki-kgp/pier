"""Pairing two Macs.

Both Macs do a Diffie-Hellman exchange and show the same 6-digit code; the person checks they
match and confirms on each Mac. The initiator commits to its key before seeing the other's, so
someone in the middle gets one guess in a million rather than being able to search for a match.
The resulting key authenticates and encrypts everything the Macs say to each other (link.py).
"""

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

# RFC 3526 group 14 (2048-bit MODP).
P = int("FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B139B22514A08798E3404DD"
        "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
        "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3DC2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F"
        "83655D23DCA3AD961C62F356208552BB9ED529077096966D670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
        "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9DE2BCBF6955817183995497CEA956AE515D2261898FA0510"
        "15728E5A8AACAA68FFFFFFFFFFFFFFFF", 16)
EXPIRES = 120


def _h(*parts) -> bytes:
    d = hashlib.sha256()
    for p in parts:
        b = p if isinstance(p, bytes) else str(p).encode()
        d.update(len(b).to_bytes(4, "big") + b)
    return d.digest()


class Pairing:
    def __init__(self, node_id: str, name: str, path: Path):
        self.node_id, self.name, self.path = node_id, name, path
        self.lock = threading.Lock()
        self.pending: dict | None = None
        try:
            self.keys = json.loads(path.read_text())
        except (OSError, ValueError):
            self.keys = {}

    # ---- stored pairs

    def key(self, peer_id: str) -> bytes | None:
        k = self.keys.get(peer_id)
        return bytes.fromhex(k["key"]) if k else None

    def forget(self, peer_id: str):
        with self.lock:
            if self.keys.pop(peer_id, None):
                self._save()

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.keys, f)
        os.replace(tmp, self.path)

    # ---- the exchange

    def start(self, peer_id: str, peer_name: str, send) -> str:
        """Initiator. `send(path, body)` posts to the peer. Returns the code to show."""
        priv, nonce = secrets.randbits(512), secrets.token_hex(16)
        pub = pow(2, priv, P)
        r = send("/pier/pair/commit", {"id": self.node_id, "name": self.name,
                                       "commit": _h("commit", pub, nonce, self.node_id).hex()})
        if r["id"] != peer_id:
            raise RuntimeError("A different Mac answered")
        send("/pier/pair/reveal", {"id": self.node_id, "pub": hex(pub), "nonce": nonce})
        return self._derive(peer_id, peer_name, priv, int(r["pub"], 16),
                            (pub, nonce, self.node_id), (int(r["pub"], 16), r["nonce"], peer_id))

    def on_commit(self, body: dict) -> dict:
        with self.lock:
            if self.pending and time.time() < self.pending["expires"] and self.pending["peer_id"] != body["id"]:
                raise RuntimeError("Already pairing with another Mac")
            priv, nonce = secrets.randbits(512), secrets.token_hex(16)
            pub = pow(2, priv, P)
            self.pending = {"peer_id": str(body["id"]), "peer_name": str(body["name"])[:80], "code": None,
                            "expires": time.time() + EXPIRES, "commit": body["commit"],
                            "priv": priv, "pub": pub, "nonce": nonce}
            return {"id": self.node_id, "pub": hex(pub), "nonce": nonce}

    def on_reveal(self, body: dict) -> dict:
        with self.lock:
            p = self.pending
            if not p or p["peer_id"] != body["id"] or not p.get("commit") or time.time() > p["expires"]:
                raise RuntimeError("No pairing in progress")
            pub, commit = int(body["pub"], 16), p.pop("commit")
        if not hmac.compare_digest(_h("commit", pub, body["nonce"], body["id"]).hex(), commit):
            self.cancel()
            raise RuntimeError("Pairing check failed")
        self._derive(p["peer_id"], p["peer_name"], p["priv"], pub,
                     (pub, body["nonce"], body["id"]), (p["pub"], p["nonce"], self.node_id))
        return {"ok": True}

    def _derive(self, peer_id, peer_name, priv, their_pub, initiator, responder) -> str:
        if not 1 < their_pub < P - 1:
            raise RuntimeError("Bad pairing key")
        transcript = _h(*initiator, *responder)
        shared = pow(their_pub, priv, P).to_bytes(256, "big")
        key = hmac.new(transcript, b"pier pair key" + shared, hashlib.sha256).digest()
        code = f"{int.from_bytes(_h('code', transcript)[:8], 'big') % 1_000_000:06d}"
        with self.lock:
            self.pending = {"peer_id": peer_id, "peer_name": peer_name, "code": code, "key": key.hex(),
                            "expires": time.time() + EXPIRES}
        return code

    def confirm(self):
        with self.lock:
            p = self.pending
            if not p or not p.get("key") or time.time() > p["expires"]:
                raise RuntimeError("The pairing code expired. Start again")
            self.keys[p["peer_id"]] = {"key": p["key"], "name": p["peer_name"], "paired_at": time.time()}
            self.pending = None
            self._save()

    def cancel(self):
        with self.lock:
            self.pending = None

    def snapshot(self) -> dict | None:
        p = self.pending
        if not p or not p.get("code") or time.time() > p["expires"]:
            return None
        return {k: p[k] for k in ("peer_id", "peer_name", "code", "expires")}
