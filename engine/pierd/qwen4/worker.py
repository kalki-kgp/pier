"""One Mac's part of a Qwen4, as its own process: `python -m pierd.qwen4.worker`, started by pierd.

Rank 0 is the main Mac: it runs the last layers (all of them when it is alone), the drafter and
the n-gram table, and answers /v1 on 127.0.0.1; pierd passes requests on to it. Rank 1 is the
helper with the first layers. It needs no model of its own: the main Mac sends it the layers and it
keeps them in ~/Library/Caches/Pier for the next time. All traffic goes through pierd's encrypted
tunnel; both processes only ever use 127.0.0.1.

PIER_SPLIT (layers per rank), PIER_REPO, MLX_RANK, PIER_LISTEN (helper: its port), PIER_NEXT (main:
the tunnel to the helper) and PIER_SHARD_PORT (main: its HTTP port).
"""

import json
import os
import re
import secrets
import shutil
import socket
import sys
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import mlx.core as mx
from huggingface_hub import snapshot_download
from mlx_lm.tokenizer_utils import load as load_tokenizer

from ..chat import ChatHandler
from ..fetch import META, fetch
from ..runtime import Cancelled, Runtime
from . import DRAFTERS, FIRST_LAYERS, is_qwen4
from .line import Drafter, Front, Helper, Sampler, Wire, Writer, help_out
from .stage import DiskTable, Grams, build, pieces, read, text_args

CACHE = Path.home() / "Library/Caches/Pier"
MOST_WORDS = 32768  # prompt and answer together


def say(rank: int, what: str):
    print(f"rank {rank}: {what}", file=sys.stderr, flush=True)


def pin_memory():
    """Keep the layers in memory for the GPU between requests."""
    mx.set_wired_limit(int(mx.device_info()["max_recommended_working_set_size"]))


def drafter_files(repo: str, revision: str) -> Path:
    want = {"revision": revision, "allow_patterns": ["*.safetensors", "*.json"]}
    try:
        return Path(snapshot_download(repo, local_files_only=True, **want))  # works without internet
    except Exception:
        return Path(snapshot_download(repo, **want))


def find(repo: str) -> Path:
    """The model's folder, downloading what is missing."""
    try:
        folder = Path(snapshot_download(repo, local_files_only=True, allow_patterns=META))
        index = json.loads((folder / "model.safetensors.index.json").read_text())
        if all((folder / f).exists() for f in set(index["weight_map"].values())):
            return folder
    except Exception:
        pass  # not here yet, or only partly
    folder = Path(snapshot_download(repo, allow_patterns=META))
    if not is_qwen4(json.loads((folder / "config.json").read_text())):
        raise ValueError(f"{repo} isn't a Qwen4 model")
    fetch(repo, "rank 0")
    return folder


# ---- the helper

class Shelf:
    """The layers this Mac was sent, on its disk: one file per piece, one folder per model version."""

    def __init__(self, repo: str, version: str):
        name = re.sub(r"[^A-Za-z0-9._-]", "-", repo)
        self.at = CACHE / name / re.sub(r"[^A-Za-z0-9._-]", "-", version)
        if self.at.parent.exists():
            for old in self.at.parent.iterdir():
                if old != self.at:
                    shutil.rmtree(old, ignore_errors=True)

    def load(self, name: str, size: int) -> dict | None:
        try:
            tensors = mx.load(str(self.at / f"{name}.safetensors"))
        except Exception:
            return None
        return tensors if sum(t.nbytes for t in tensors.values()) == size else None

    def keep(self, name: str, tensors: dict, size: int):
        """Stored for the next time, unless the disk is getting full."""
        try:
            self.at.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(self.at).free < size + 5e9:
                return
            part = self.at / f"{name}.part.safetensors"
            mx.save_safetensors(str(part), tensors)
            part.rename(self.at / f"{name}.safetensors")
        except (OSError, RuntimeError) as e:
            say(1, f"not stored: {e}")


def helper(repo: str):
    server = socket.create_server(("127.0.0.1", int(os.environ["PIER_LISTEN"])))
    conn, _ = server.accept()
    server.close()
    wire = Wire(conn)
    head, _ = wire.recv()
    sizes, args = head["sizes"], text_args(head["config"])
    shelf, weights, missing = Shelf(repo, head["version"]), {}, []
    for name, size in sizes.items():
        got = shelf.load(re.sub(r"[^a-z0-9-]", "", name), size)
        if got is None:
            missing.append(name)
        else:
            weights.update(got)
    wire.send({"missing": missing})
    done, total = 0, sum(sizes[n] for n in missing)
    for name in missing:
        tensors = {}
        while True:
            head, arrays = wire.recv()
            if "tensor" not in head:
                break
            tensors[head["tensor"]] = arrays[0]
            done += arrays[0].nbytes
            say(1, f"download {done} of {total}")
        shelf.keep(re.sub(r"[^a-z0-9-]", "", name), tensors, sizes[name])
        weights.update(tensors)
    count = len(sizes) - 1                   # all but the word table are layers
    pin_memory()
    stage = build(args, weights, 0, count)
    del weights
    mx.clear_cache()
    say(1, f"layers 0-{count - 1}, {mx.get_active_memory() / 1e9:.2f} GB")
    wire.send({"ready": True})
    help_out(wire, stage)


# ---- the main Mac

def set_up_helper(wire: Wire, folder: Path, config: dict, args, count: int):
    """Makes sure the helper has its layers. Returns once it is loading them."""
    need = pieces(read(folder, args), count)
    wire.send({"version": folder.name, "config": {k: v for k, v in config.items() if not k.startswith("quantization")},
               "sizes": {name: sum(t.nbytes for t in tensors.values()) for name, tensors in need.items()}})
    missing = wire.recv()[0]["missing"]
    for name in missing:
        for k in list(need[name]):
            wire.send({"tensor": k}, need[name].pop(k))
            while wire.out.qsize() > 2:      # the disk is faster than the cable: don't pile it up in memory
                time.sleep(.005)
        wire.send({"end": name})


class Qwen4(Runtime):
    """Pier's usual runtime (one MLX thread, a queue of requests) around a Writer."""

    def __init__(self, count: int, next_port: int | None):
        super().__init__()
        self.count, self.next_port = count, next_port

    def _load(self, repo: str):
        self.state = "loading"
        folder = find(repo)
        config = json.loads((folder / "config.json").read_text())
        args = text_args(config)
        n = args.num_hidden_layers
        pin_memory()
        self.tokenizer = load_tokenizer(folder)
        table = Grams(args, DiskTable(folder, args))
        wire = None
        if self.count:
            wire = Wire(socket.create_connection(("127.0.0.1", self.next_port)))
            set_up_helper(wire, folder, config, args, self.count)
        weights, first = read(folder, args), self.count or FIRST_LAYERS
        back = build(args, weights, first, n)
        words = build(args, weights, 0, 0).embed_tokens
        front = Front(build(args, weights, 0, first)) if wire is None else Helper(wire)
        del weights
        drafter = None
        if found := DRAFTERS.get((args.hidden_size, n)):
            drafter = Drafter(drafter_files(*found), words, back.lm_head)
            if min(drafter.taps) < first:    # it listens to layers that aren't on this Mac
                drafter = None
        if wire is not None:
            wire.recv()                      # it says so when its layers are in memory
        try:
            advice = json.loads((folder / "generation_config.json").read_text())
        except (OSError, ValueError):
            advice = {}
        eos = args.eos_token_id
        self.ends = {*self.tokenizer.eos_token_ids, *(eos if isinstance(eos, list) else [eos])}
        self.advice, self.repo = advice, repo
        self.writer = Writer(front, back, table, drafter)
        self.writer.warm_up()
        mx.clear_cache()
        self.weights_bytes, self.loaded_at, self.state = mx.get_active_memory(), time.time(), "ready"
        say(0, f"layers {self.count}-{n - 1}, {self.weights_bytes / 1e9:.2f} GB"
               f"{'' if drafter else ', no drafter for this model'}")

    def _prompt(self, messages, params):
        """The conversation as word ids, and how many of them the next question will repeat."""
        extra = dict(params.get("chat_template_kwargs") or {})
        if (effort := params.get("reasoning_effort")) is not None:
            extra.setdefault("enable_thinking", effort not in ("none", "off"))
        ids = [list(self.tokenizer.apply_chat_template(messages, add_generation_prompt=g, tokenize=True, **extra))
               for g in (True, False)]
        return ids[0], len(ids[1]) if ids[0][:len(ids[1])] == ids[1] else 0

    def _generate(self, messages, params, s):
        self.queued -= 1
        if s.cancelled:
            return
        self.active += 1
        try:
            prompt, turn = self._prompt(messages, params)
            room = MOST_WORDS - len(prompt)
            if room < 1:
                raise ValueError(f"This conversation is too long: {len(prompt)} tokens of at most {MOST_WORDS}")
            limit = min(int(params.get("max_tokens") or params.get("max_completion_tokens") or room), room)

            def setting(name, default):
                value = params.get(name)
                return self.advice.get(name, default) if value is None else value
            seed = params.get("seed")
            pick = Sampler(float(params.get("temperature") if params.get("temperature") is not None else 0.7),
                           float(setting("top_p", 1.0)), int(setting("top_k", 0)), float(setting("min_p", 0.0)),
                           secrets.randbits(31) if seed is None else int(seed))
            talk = Speech(self.tokenizer, self.ends, prompt, params.get("stop"), s)
            t = self.writer.write(prompt, limit, pick, self.ends, talk.add, turn)
            if s.cancelled:
                raise Cancelled()
            talk.close()
            self.served += 1
            self.tokens_out += t["words"]
            self.last_tps = (t["words"] - 1) / t["write_s"] if t["words"] > 8 else self.last_tps
            self.last_prompt_tps = t["read"] / t["read_s"]
            self.peak_bytes = mx.get_peak_memory()
            say(0, f"answered: read {t['read']} of {len(prompt)} tokens in {t['read_s']:.2f} s, wrote {t['words']} at "
                   f"{(t['words'] - 1) / max(t['write_s'], 1e-9):.1f} a second, {t['words'] / max(t['rounds'], 1):.1f} a round, "
                   f"waited {t['waited'] / max(t['write_s'], 1e-9):.0%}, peak {self.peak_bytes / 1e9:.1f} GB")
            s.finish(talk.reason, len(prompt), t["words"])
        except Cancelled:
            pass
        finally:
            self.active -= 1


class Speech:
    """Turns words into text for the client: thinking apart from the answer, cut at stop strings."""

    def __init__(self, tok, ends, prompt, stops, stream):
        self.tok, self.ends, self.s = tok, ends, stream
        self.stops = [x for x in ([stops] if isinstance(stops, str) else stops or []) if x]
        self.open, self.shut = (tok.convert_tokens_to_ids(t) if tok.has_thinking else None
                                for t in ("<think>", "</think>"))
        last = next((w for w in reversed(prompt) if w in (self.open, self.shut) and w is not None), None)
        self.thinking = last is not None and last == self.open
        self.text, self.sent, self.cut, self.reason = "", 0, False, "length"
        self.d = tok.detokenizer
        self.d.reset()

    def add(self, words) -> bool:
        for w in words:
            if w in self.ends:
                self.reason = "stop"
                break
            if w is not None and w in (self.open, self.shut):
                self._flush(final=True)
                self.thinking = w == self.open
                self.text, self.sent = "", 0
                self.d.reset()
                continue
            self.d.add_token(w)
        return self._flush() or self.s.cancelled

    def _flush(self, final=False) -> bool:
        if final:
            self.d.finalize()
        self.text += self.d.last_segment
        if self.thinking:
            self.s.put(self.text[self.sent:], "reasoning")
            self.sent = len(self.text)
            return False
        hit = min((i for x in self.stops if (i := self.text.find(x)) >= 0), default=None)
        if hit is not None:
            self.s.put(self.text[self.sent:hit])
            self.sent, self.cut, self.reason = max(self.sent, hit), True, "stop"
            return True
        # Hold back an ending that could be the start of a stop string.
        held = 0 if final else max((n for x in self.stops for n in range(1, len(x)) if self.text.endswith(x[:n])), default=0)
        self.s.put(self.text[self.sent:len(self.text) - held])
        self.sent = max(self.sent, len(self.text) - held)
        return False

    def close(self):
        if not self.cut:
            self._flush(final=True)


def main_mac(repo: str, count: int):
    rt = Qwen4(count, int(os.environ.get("PIER_NEXT") or 0) or None)

    class Handler(ChatHandler):
        def do_POST(self):
            self.chat(rt, self.body())

    # Listening from the start, so nothing is refused once the runtime says it is ready.
    server = ThreadingHTTPServer(("127.0.0.1", int(os.environ["PIER_SHARD_PORT"])), Handler)
    rt.load(repo)
    while rt.state == "loading":
        time.sleep(.1)
    if rt.state != "ready":
        raise RuntimeError(rt.error)
    server.serve_forever()


def main():
    rank, split, repo = int(os.environ["MLX_RANK"]), json.loads(os.environ["PIER_SPLIT"]), os.environ["PIER_REPO"]
    if rank:
        helper(repo)
    else:
        main_mac(repo, split[1] if len(split) > 1 else 0)


if __name__ == "__main__":
    main()
