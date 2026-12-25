"""Writing with Qwen4: guess a few words, check them all in one go, keep what was right.

On two Macs it runs as an assembly line. While the main Mac (the last layers) checks one small
group of guessed words, the helper (the first layers) is already working on the next group. When
the guesses change on the way, the group in flight is cut at the first changed word and the new
guesses follow behind it, so the line rarely stops.

Every word is chosen by the full model, and the random choice for word number i depends only on the
seed and on i (Sampler), so guesses decide how fast it goes and not what it says. The one exception
is rounding: when two words are as good as equal, the size of a group can tip the balance. At full
precision every group size writes the same text.
"""

import json
import queue
import select
import socket
import struct
import threading
import time

import mlx.core as mx
import mlx.nn as nn
import numpy as np

from .draft import load_draft
from .stage import Given

CHUNK = 1024  # prompt words per pass
MARKS = 2    # conversations kept ready to carry on

_KINDS = {"uint32": np.uint32, "int32": np.int32, "float16": np.float16, "float32": np.float32,
          "uint8": np.uint8, "bfloat16": np.uint16}  # numpy has no bfloat16: its bits travel as uint16


class Wire:
    """Messages between the two Macs: a JSON header, then raw arrays. Sent from a thread, so a
    long prompt going out never blocks the answers coming in."""

    def __init__(self, sock):
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.s, self.out, self.busy = sock, queue.SimpleQueue(), None
        threading.Thread(target=self._pump, args=(self.s, self.out), daemon=True).start()

    @staticmethod
    def _pump(sock, out):
        try:
            for data in iter(out.get, None):
                sock.sendall(data)
        except OSError:
            while out.get() is not None:  # the reading side reports the lost connection
                pass

    def stay_warm(self, seconds):
        """Wait for the next message with the GPU lightly busy, for at most this long. After an
        idle gap of 15 ms or more an M5 runs its next pass 25-34% slower: it drops its clock."""
        if self.busy is None:                # made here because MLX ties unfinished work to its thread
            self.busy = mx.random.normal((256, 256))
        end = time.perf_counter() + seconds
        while time.perf_counter() < end and not select.select([self.s], [], [], 0)[0]:
            mx.eval(self.busy @ self.busy)

    def send(self, head, *arrays):
        about, raw = [], []
        for a in arrays:
            kind = str(a.dtype).split(".")[-1]
            raw.append(np.array(a.view(mx.uint16) if kind == "bfloat16" else a).tobytes())
            about.append((kind, a.shape))
        h = json.dumps({**head, "arrays": about}).encode()
        self.out.put(struct.pack("<I", len(h)) + h + b"".join(raw))

    def _read(self, n):
        buf, got = bytearray(n), 0
        view = memoryview(buf)
        while got < n:
            k = self.s.recv_into(view[got:])
            if not k:
                raise ConnectionError("The other Mac closed the connection")
            got += k
        return buf

    def recv(self):
        head, out = json.loads(self._read(struct.unpack("<I", self._read(4))[0])), []
        for kind, shape in head.pop("arrays"):
            t = np.dtype(_KINDS[kind])
            a = mx.array(np.frombuffer(self._read(t.itemsize * int(np.prod(shape))), t).reshape(shape))
            out.append(a.view(mx.bfloat16) if kind == "bfloat16" else a)
        return head, out

    def close(self):
        self.out.put(None)
        try:
            self.s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.s.close()


class Front:
    """The first layers, on this Mac."""

    def __init__(self, stage):
        self.stage, self.due, self.marks = stage, [], {}

    def ask(self, ids, grams, keep=None, drop=0, undoable=False):
        if keep is not None:
            self.stage.keep(keep, drop)
        Given.rows = grams
        x, _ = self.stage(ids, undoable=undoable)
        mx.async_eval(x, self.stage.state)
        self.due.append(x)

    def get(self):
        return self.due.pop(0)

    def drain(self):
        self.due.clear()

    def reset(self):
        self.stage.reset()

    def mark(self, slot):
        self.marks[slot] = self.stage.mark()

    def recall(self, slot):
        self.stage.recall(self.marks[slot])

    def forget(self, slot):
        self.marks.pop(slot, None)


class Helper:
    """The same, on the other Mac."""

    def __init__(self, wire):
        self.w, self.due = wire, 0

    def ask(self, ids, grams, keep=None, drop=0, undoable=False):
        self.w.send({"op": "run", "keep": keep, "drop": drop, "undoable": undoable}, ids, grams)
        self.due += 1

    def get(self):
        self.w.stay_warm(.2)
        _, (x,) = self.w.recv()
        self.due -= 1
        return x

    def drain(self):
        while self.due:
            self.get()

    def _tell(self, op, **more):
        self.w.send({"op": op, **more})

    def reset(self):
        self._tell("reset")

    def mark(self, slot):
        self._tell("mark", slot=slot)

    def recall(self, slot):
        self._tell("recall", slot=slot)

    def forget(self, slot):
        self._tell("forget", slot=slot)


def help_out(wire, stage):
    """The helper's side: run its layers for the main Mac until the connection closes."""
    front = Front(stage)
    while True:
        wire.stay_warm(.05)
        head, arrays = wire.recv()
        op = head.pop("op")
        if op == "run":
            front.ask(*arrays, **head)
            wire.send({}, front.get())
        elif op in ("reset", "mark", "recall", "forget"):
            getattr(front, op)(**head)
            if op == "reset":
                mx.clear_cache()
        else:
            raise ValueError(f"Unknown request {op}")


class Sampler:
    """Picks the next word at random, with dice tied to the word's place in the answer."""

    def __init__(self, temp=0.7, top_p=1.0, top_k=0, min_p=0.0, seed=0):
        self.temp, self.top_p, self.top_k, self.min_p, self.seed = temp, top_p, top_k, min_p, seed
        self._dice = {}

    def dice(self, at, words):
        """The luck of every word of the vocabulary for word number `at`; guesser and model both need it."""
        if at not in self._dice:
            if len(self._dice) > 64:
                self._dice = {k: v for k, v in self._dice.items() if k > at - 32}
            self._dice[at] = mx.random.gumbel((words,), key=mx.random.key((self.seed * 1_000_003 + at) % 2**63))
        return self._dice[at]

    def _likely(self, x):
        """Rules out what top_p and min_p rule out. x: [rows, candidates], any order."""
        if self.top_p >= 1 and self.min_p <= 0:
            return x
        order = mx.argsort(-x, axis=-1)
        p = mx.softmax(mx.take_along_axis(x, order, axis=-1), axis=-1)
        keep = mx.cumsum(p, axis=-1) - p < self.top_p if self.top_p < 1 else mx.ones(p.shape, mx.bool_)
        if self.min_p > 0:
            keep = keep & (p >= self.min_p * p[..., :1])
        return mx.where(mx.put_along_axis(mx.zeros(keep.shape, mx.bool_), order, keep, axis=-1), x, -mx.inf)

    def guess(self, at, words):
        """How the drafter should choose among its candidates, to land on the word this will pick."""
        if self.temp <= 0:
            return None
        return lambda scores, options, i: \
            self._likely(scores.astype(mx.float32) / self.temp) + self.dice(at + i, words)[options]

    def __call__(self, x, at):
        """x: [n, words] scores, the first row for word number `at`. Returns n words."""
        if self.temp <= 0:
            return mx.argmax(x, axis=-1)
        words, x = x.shape[-1], x.astype(mx.float32) / self.temp
        dice = mx.stack([self.dice(at + i, words) for i in range(len(x))])
        if 0 < self.top_k < words:
            options = mx.argpartition(-x, self.top_k - 1, axis=-1)[:, :self.top_k]
            x = self._likely(mx.take_along_axis(x, options, axis=-1)) + mx.take_along_axis(dice, options, axis=-1)
            return mx.take_along_axis(options, mx.argmax(x, axis=-1, keepdims=True), axis=-1)[:, 0]
        return mx.argmax(self._likely(x) + dice, axis=-1)


class Drafter:
    """DFlash 2: guesses words from what the big model's middle layers made of the text so far."""

    def __init__(self, where, embed, head, bits=4):
        self.m = load_draft(where)
        nn.quantize(self.m, 64, bits,
                    class_predicate=lambda p, m: isinstance(m, nn.Linear) and min(m.weight.shape) >= 512)
        mx.eval(self.m.parameters())
        self.m.embed_tokens, self.m.lm_head = embed, head  # it shares the big model's word tables
        self.taps = tuple(i + 1 for i in self.m.config.target_layer_ids)
        self.window = self.m.config.sliding_window - 1

    def join(self, seen):
        return mx.concatenate([seen[i] for i in self.taps], axis=-1)

    def start(self, context, n):             # context: join() of the newest words, n: words so far
        self.cache, self.context = self.m.make_cache(), context
        for c in self.cache:
            c.offset = n - context.shape[1]

    def saw(self, seen, n):
        self.context = self.join(seen)[:, :n]

    def guess(self, word, n, pick, at):
        """n words after `word`, the first of them word number `at` of the answer."""
        ids = mx.array([[word] + [self.m.config.mask_token_id] * n])
        return self.m.propose(ids, self.context, self.cache, pick.guess(at, self.m.config.vocab_size))[0].tolist()


class Pace:
    """How many words to check at once. More is better while the guesses are good, as on code; on
    prose most of a big group is thrown away. Decided anew for every group, from how many of the
    latest guesses were right and what one more word costs on this Mac."""

    def __init__(self, sizes, redo):
        self.sizes, self.redo = sizes, redo  # redo: what a wrong guess costs on top, in groups
        self.extra = .15                     # what one more word costs, against a group's fixed cost
        self.start()

    def start(self):
        self.right, self.tried = 3.0, 4.0

    def saw(self, good, guessed):
        if guessed:
            self.right = .9 * self.right + good
            self.tried = .9 * self.tried + min(good + 1, guessed)

    def size(self):
        p = min(self.right / self.tried, .995)

        def words_per_time(n):
            all_right = p ** (n - 1)
            return (1 - p ** n) / (1 - p) / ((1 + self.extra * n) * (1 + self.redo * (1 - all_right)))
        return max(self.sizes, key=words_per_time)


class Mark:
    def __init__(self, slot, ids, back, context):
        self.slot, self.ids, self.back, self.context = slot, ids, back, context


class Writer:
    """`front` has the first layers (Front or Helper), `back` the rest."""

    def __init__(self, front, back, grams, drafter=None):
        self.front, self.back, self.grams, self.drafter = front, back, grams, drafter
        self.taps = drafter.taps if drafter else ()
        self.marks: list[Mark] = []          # least recently used first
        self.line = isinstance(front, Helper) and drafter is not None
        self.pace = Pace(range(2, 4), 1) if self.line else Pace(range(2, 9), 0)
        self.rounds, self.waited = 0, 0.0

    def warm_up(self):
        """A few words now, so that a problem shows here and the first request finds everything
        warm; and how long groups of two sizes take, for the pace."""
        words, sizes = list(range(100, 164)), self.pace.sizes
        took = {}
        for n in (sizes[0], sizes[0], sizes[-1]):
            self.pace.sizes = [n]
            t = self.write(words, 24, Sampler(), (), lambda new: False)
            took[n] = t["write_s"] / max(t["rounds"], 1)
        self.pace.sizes = sizes
        each = (took[sizes[-1]] - took[sizes[0]]) / (sizes[-1] - sizes[0])
        self.pace.extra = min(max(each / max(took[sizes[0]] - sizes[0] * each, 1e-6), .02), 1)

    def write(self, prompt, limit, pick, ends, show, turn=0):
        """Writes until a word in `ends`, `limit` words, or `show(words)` returning True; it gets
        words as soon as they are certain. `turn`: how many words of the prompt the next question
        will start with too. Returns {read_s, read, write_s, words, rounds, waited}; the last is
        how long the main Mac had nothing to do but wait for the helper while writing."""
        self.front.drain()                   # a request that failed half way may have left some
        self.pace.start()
        t0 = time.perf_counter()
        scores, read = self._read(prompt, turn)
        out = [pick(scores, 0).item()]
        t1, self.rounds, self.waited = time.perf_counter(), 0, 0.0
        if not (show(out[:]) or out[0] in ends or limit <= 1):
            (self._line if self.line else self._turns)(prompt, out, limit, pick, ends, show)
        write_s = time.perf_counter() - t1
        self.front.drain()
        self.front.reset()                   # the next question starts from a mark, not from here
        self.back.reset()
        mx.clear_cache()
        return {"read_s": t1 - t0, "read": read, "write_s": write_s, "words": len(out),
                "rounds": self.rounds, "waited": self.waited}

    def _read(self, prompt, turn):
        """Reads the prompt, carrying on from the longest earlier one it starts with."""
        front, back, d = self.front, self.back, self.drafter
        mark = max((m for m in self.marks if len(m.ids) < len(prompt) and prompt[:len(m.ids)] == m.ids),
                   key=lambda m: len(m.ids), default=None)
        if mark:
            front.recall(mark.slot)
            back.recall(mark.back)
            self.marks.remove(mark)
            self.marks.append(mark)
        else:
            front.reset()
            back.reset()
        start, context = len(mark.ids) if mark else 0, mark.context if mark else None
        turn = turn if start < turn < len(prompt) else 0
        edges = sorted({*range(start, len(prompt), CHUNK), *([turn] if turn else []), len(prompt)})
        slot = self._free_slot() if turn else None
        for a, b in zip(edges, edges[1:]):   # all at once: the front works ahead while the back reads
            front.ask(mx.array([prompt[a:b]]), self.grams(prompt[:a], prompt[a:b]))
            if b == turn:
                front.mark(slot)
        for a, b in zip(edges, edges[1:]):
            x, seen = back(front.get(), taps=self.taps)
            x = x[:, -1:]
            if d:
                new = d.join(seen)
                context = mx.contiguous((mx.concatenate([context, new], axis=1) if context is not None else new)[:, -d.window:])
            mx.eval(x, back.state, *([context] if d else []))
            if b == turn:
                self.marks.append(Mark(slot, prompt[:turn], back.mark(), context))
        if d:
            d.start(context, len(prompt))
        return x[0], len(prompt) - start

    def _free_slot(self):
        while len(self.marks) >= MARKS:
            self.front.forget(self.marks.pop(0).slot)
        return next(i for i in range(MARKS) if all(m.slot != i for m in self.marks))

    def _check(self, streams, ids, out, pick):
        """What the big model says after each word of this group, and how many of them it agrees with."""
        x, seen = self.back(streams, taps=self.taps, undoable=True)
        best = pick(x[0], len(out))
        mx.async_eval(best, self.back.state, seen)
        best = best.tolist()
        good = next((i for i, w in enumerate(ids[1:]) if w != best[i]), len(ids) - 1)
        self.rounds += 1
        return ids[1:good + 1] + [best[good]], good, seen

    @staticmethod
    def _add(out, new, limit, ends, show):
        """Adds words to the answer; True when it is finished."""
        end = next((i for i, w in enumerate(new) if w in ends), None)
        new = (new if end is None else new[:end + 1])[:limit - len(out)]
        out += new
        return bool(show(new)) or end is not None or len(out) >= limit

    def _turns(self, prompt, out, limit, pick, ends, show):
        """One group at a time through all layers."""
        keep = None
        while True:
            guess = self.drafter.guess(out[-1], self.pace.size() - 1, pick, len(out)) if self.drafter else []
            ids = [out[-1]] + guess
            self.front.ask(mx.array([ids]), self.grams(prompt + out[:-1], ids), keep, 0, True)
            if keep is not None:
                self.back.keep(keep)
            new, good, seen = self._check(self.front.get(), ids, out, pick)
            if self._add(out, new, limit, ends, show):
                return
            keep = good + 1
            self.pace.saw(good, len(guess))
            if self.drafter:
                self.drafter.saw(seen, keep)

    def _line(self, prompt, out, limit, pick, ends, show):
        front, back, d = self.front, self.back, self.drafter
        flying = []                          # groups on their way, oldest first
        stale = 0                            # results on their way that nobody needs any more

        def send(ids, keep=None, drop=0):
            rows = self.grams(prompt + out[:-1] + sum(flying, []), ids)
            front.ask(mx.array([ids]), rows, keep, drop, True)
            flying.append(ids)

        def restart(keep=None, drop=0):      # nothing useful in flight: two new groups at once
            n = self.pace.size()
            g = d.guess(out[-1], 2 * n - 1, pick, len(out))
            send([out[-1]] + g[:n - 1], keep, drop)
            send(g[n - 1:])

        restart()
        while True:
            t = time.perf_counter()
            for _ in range(stale):
                front.get()
            stale, streams = 0, front.get()
            self.waited += time.perf_counter() - t
            ids, after = flying
            new, good, seen = self._check(streams[:, :len(ids)], ids, out, pick)  # it may have been cut since
            if self._add(out, new, limit, ends, show):
                return
            d.saw(seen, good + 1)
            flying.pop(0)
            right = good + 1 == len(ids) and after[0] == new[-1]
            self.pace.saw(good + right, len(ids))  # the first word of the next group was a guess too
            if right:                        # one more group onto the line
                n = self.pace.size()
                g = d.guess(out[-1], len(after) - 1 + n, pick, len(out))
                same = next((i for i, (x, y) in enumerate(zip(g, after[1:])) if x != y), len(after) - 1)
                if same < len(after) - 1:    # it now thinks otherwise: cut the flying group there
                    flying[0] = after[:same + 1]
                    send(g[same:same + n], keep=same + 1)
                else:
                    send(g[same:])
            else:
                if good + 1 < len(ids):
                    back.keep(good + 1)
                flying.clear()
                stale = 1
                restart(good + 1, 1)
