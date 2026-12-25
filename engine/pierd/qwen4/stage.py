"""Qwen4 cut into stages, so each Mac runs a run of consecutive layers.

A stage can take back its newest words (`keep`), which guessing ahead needs: the attention caches
are trimmed, and the recurrent layers replay only the kept words from the state they had before.
It can also save and restore everything it remembers (`mark`, `recall`), so the next question in a
conversation doesn't read the whole conversation again.
"""

import fcntl
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace as NS

import mlx.core as mx
import mlx.nn as nn
import numpy as np
from mlx_lm.models.cache import ArraysCache, CacheList, KVCache
from mlx_lm.models.qwen4_exp import layers as L
from mlx_lm.models.qwen4_exp.checkpoint import sanitize
from mlx_lm.models.qwen4_exp.config import ModelArgs
from mlx_lm.models.qwen4_exp.layers import DecoderLayer, GatedResidual, NGramEmbedding

# Record what a pass did to the recurrent caches. mlx-lm calls these two helpers by name.
_log = None
_delta, _last = L.gated_delta_update, L._keep_last


def _delta_logged(q, k, v, **kw):
    if _log is not None:
        _log.append(("delta", (q, k, v), kw))
    return _delta(q, k, v, **kw)


def _last_logged(x, *, n, lengths=None):
    if _log is not None:
        _log.append(("last", x, n))
    return _last(x, n=n, lengths=lengths)


L.gated_delta_update, L._keep_last = _delta_logged, _last_logged


class Stage(nn.Module):
    """Layers lo..hi-1 of the model; the first stage also embeds, the last one also predicts."""

    def __init__(self, args, lo, hi):
        super().__init__()
        self._a, self._lo, self._hi = args, lo, hi
        self.first, self.last = lo == 0, hi == args.num_hidden_layers
        self.layers = [DecoderLayer(args, layer_idx=i) for i in range(lo, hi)]
        if self.first:
            self.embed_tokens = nn.Embedding(args.vocab_size, args.hidden_size)
        if self.last:
            self.hyper_connection_mixer = GatedResidual(args, use_combine=False)
            self.lm_head = nn.Linear(args.hidden_size, args.vocab_size, bias=False)
        self.reset()

    def reset(self):
        self._cache = [CacheList(KVCache(), KVCache()) if l.layer_type == "full_attention"
                       else ArraysCache(2 if l.ple is None else 4) for l in self.layers]
        self._past = []                      # what the newest undoable passes did, newest last

    def __call__(self, x, ids=None, taps=(), undoable=False):
        """x: word ids for the first stage, else the streams from the stage before.
        Returns (streams or scores, {layer: its mixed input} for the `taps` layers here)."""
        global _log
        if self.first:
            ids, x = x, mx.tile(self.embed_tokens(x), (1, 1, self._a.hc_count))
        n, seen, logs = x.shape[1], {}, []
        mask = "causal" if n > 1 else None
        for i, (layer, cache) in enumerate(zip(self.layers, self._cache), self._lo):
            if i in taps:                    # what this layer's mixer makes of the streams
                seen[i] = layer.attn_hyper_connection(x)[0]
            _log = [] if undoable else None
            before = cache[1] if undoable and layer.layer_type != "full_attention" else None
            x = layer(x, mask=mask, conv_mask=None, cache=cache, ids=ids)
            logs.append((_log, before))
            _log = None
        self._past = (self._past + [(logs, n)])[-2:] if undoable else []
        if self.last:
            x = self.lm_head(self.hyper_connection_mixer(x))
        return x, seen

    def keep(self, n, drop=0):
        """Take back all but the first n words of the last (undoable) pass. With drop=1 the last
        pass goes completely, and n counts in the pass before it."""
        for _ in range(drop):
            self._back_to(0)
            self._past.pop()
        self._back_to(n)

    def _back_to(self, n):
        logs, size = self._past[-1]
        self._past[-1] = logs, n             # it can be cut again later: the log still has the whole pass
        drop = size - n
        if drop <= 0:
            return
        for layer, cache, (log, before) in zip(self.layers, self._cache, logs):
            if layer.layer_type == "full_attention":
                for c in cache.caches:
                    c.trim(drop)
                continue
            lasts = [(x, k) for kind, x, k in log if kind == "last"]
            if layer.ple is not None:        # [n-gram history], short convolution, then the layer's own
                if len(lasts) == 3:
                    hist, k = lasts[0]
                    cache[3] = hist[:, n:n + k] ^ layer.ple.ple_embedding.eos_token_id
                conv, c = lasts[-2]
                cache[2] = mx.contiguous(conv[:, n:n + c])
            x, k = lasts[-1]
            cache[0] = mx.contiguous(x[:, n:n + k])
            if n == 0:
                cache[1] = before
                continue
            (q, key, v), kw = next((a, b) for kind, a, b in log if kind == "delta")
            kw = {**kw, "a": kw["a"][:, :n], "b": kw["b"][:, :n], "state": before}
            cache[1] = _delta(q[:, :n], key[:, :n], v[:, :n], **kw)[1]

    @property
    def state(self):
        return [c.state for c in self._cache]

    def mark(self):
        """A copy of what these layers remember of the text so far."""
        out = []
        for c in self._cache:
            if hasattr(c, "caches"):         # attention: two caches, only the filled part of each
                for kv in c.caches:
                    out += [mx.contiguous(kv.keys[..., :kv.offset, :]), mx.contiguous(kv.values[..., :kv.offset, :])]
            else:
                out += c.cache
        mx.eval([a for a in out if a is not None])
        return out

    def recall(self, mark):
        """Carry on from a mark() of these layers."""
        self.reset()
        it = iter(mark)
        for c in self._cache:
            if hasattr(c, "caches"):
                for kv in c.caches:
                    kv.keys, kv.values = next(it), next(it)
                    kv.offset = kv.keys.shape[2]
            else:
                for i in range(len(c.cache)):
                    c[i] = next(it)


class DiskTable:
    """The quantized n-gram table, read row by row from the model files instead of held in memory."""

    def __init__(self, folder, args):
        folder, starts, found = Path(folder), None, {}
        names = json.loads((folder / "model.safetensors.index.json").read_text())["weight_map"]
        for name, file in names.items():
            m = re.search(r"\.ple\.ple_embedding\.ngram_embedding\.(shards\.)?(\d+)\.(weight|scales|biases)$", name)
            if m:
                found.setdefault(file, []).append((name, int(m[2]), m[3]))
                if m[1] and starts is None:  # one long table in equal shards: where each head's rows start
                    starts = [int(x) for x in NGramEmbedding(args, ple_layer_index=0)._offsets.tolist()]
        if not found:
            raise ValueError("This build of the model has no quantized n-gram table")
        self.at, shapes = {}, {}             # (table, part) -> file, where its rows start
        for file, items in found.items():
            fd = os.open(folder / file, os.O_RDONLY)
            fcntl.fcntl(fd, fcntl.F_RDAHEAD, 0)  # the rows are all over the place: reading ahead only wastes memory
            size = int.from_bytes(os.pread(fd, 8, 0), "little")
            head = json.loads(os.pread(fd, size, 8))
            for name, h, part in items:
                t = head[name]
                self.at[h, part] = fd, 8 + size + t["data_offsets"][0]
                shapes[part] = t["shape"], {"U32": np.uint32, "BF16": np.uint16, "F16": np.float16, "F32": np.float32}[t["dtype"]]
        self.per = shapes["weight"][0][0] if starts else None
        self.starts, self.heads = starts, len(starts) if starts else 1 + max(h for h, _ in self.at)
        self.parts = [(p, shapes[p][0][1], shapes[p][1]) for p in ("weight", "scales", "biases")]
        wide = args.ple_embed_dim // self.heads  # numbers per row; how they are packed differs between builds
        self.group, self.bits = wide // self.parts[1][1], self.parts[0][1] * 32 // wide
        self.pool = ThreadPoolExecutor(16)

    def rows(self, rows):                    # rows: [B, S, heads] -> [B, S, heads * dim]
        shape, want = rows.shape, np.array(rows).reshape(-1).tolist()
        out = [np.empty((len(want), n), kind) for _, n, kind in self.parts]
        into = [(p, memoryview(o).cast("B"), o[0].nbytes) for (p, _, _), o in zip(self.parts, out)]

        def some(first):                     # the reads let go of Python's lock, so 16 run at once
            for i in range(first, len(want), 16):
                h, r = i % self.heads, want[i]
                if self.starts:
                    h, r = divmod(r + self.starts[h], self.per)
                for part, to, n in into:
                    fd, start = self.at[h, part]
                    os.preadv(fd, [to[i * n:(i + 1) * n]], start + r * n)
        list(self.pool.map(some, range(min(16, len(want)))))
        w, s, b = (mx.array(o) for o in out)
        s, b = (t.view(mx.bfloat16) if t.dtype == mx.uint16 else t for t in (s, b))
        return mx.dequantize(w, s, b, group_size=self.group, bits=self.bits).reshape(*shape[:-1], -1)


class _Row:                                  # stands in for one nn.Embedding: collects its rows
    def __init__(self, box):
        self.box = box

    def __call__(self, rows):
        self.box.append(rows)
        return rows[..., None]


class Grams:
    """N-gram rows for new words, given the words before them. The main Mac looks them up for
    whichever Mac has the layer that uses them: they depend on the word ids alone."""

    def __init__(self, args, disk):
        self.emb, self.disk = NGramEmbedding(args, ple_layer_index=0), disk

    def __call__(self, before, ids):         # lists of word ids: those so far, and the new ones
        two, box = before[-2:], []
        self.emb.ngram_embedding = [_Row(box) for _ in range(self.emb.ngram_heads)]
        self.emb(mx.array([two + ids]))      # its own hashing; only the reads are ours
        return self.disk.rows(mx.stack(box, axis=-1))[:, len(two):]


class Given(nn.Module):
    """Takes the place of the n-gram lookup in a stage that is handed the rows."""
    rows = None

    def __init__(self, eos):
        super().__init__()
        self.eos_token_id = eos

    def __call__(self, ids, cache=None):
        return Given.rows


def text_args(config: dict):
    return ModelArgs.from_dict(config).text


def read(folder, args):
    """The model's tensors under mlx-lm's names, lazy: nothing is read until it is used."""
    weights = {k: v for f in sorted(Path(folder).glob("*.safetensors")) for k, v in mx.load(str(f)).items()}
    # Some builds bring a leftover scale of 1 for the n-gram table, which mlx-lm takes for another format.
    if any(k.endswith("ngram_embedding.weight_scale") and v.astype(mx.float32).max().item() != 1 for k, v in weights.items()):
        raise ValueError("This build of the model stores its n-gram table in a way Pier doesn't know")
    # Some also bring mtp layers, which guess ahead too; DFlash 2 does that here.
    weights = {k: v for k, v in weights.items() if not k.endswith("ngram_embedding.weight_scale") and "mtp" not in k.split(".")}
    if not any(k.startswith("model.layers.") for k in weights):  # mlx-vlm's layout: let mlx-lm convert it
        table = NGramEmbedding(args, ple_layer_index=0)
        layers = {i - 1: NS(ple=NS(ple_embedding=table)) for i in args.ple_layer_ids}
        weights = sanitize(NS(args=NS(text=args), model=NS(layers=layers)), weights)
    return {k: v for k, v in weights.items() if "ngram_embedding" not in k}  # it stays on the SSD: DiskTable


def pieces(weights, count):
    """What the helper needs for the first `count` layers, in pieces it can store: name -> tensors."""
    out = {"embed": {}, **{f"layer-{i:02d}": {} for i in range(count)}}
    for k, v in weights.items():
        if k.startswith("model.embed_tokens."):
            out["embed"][k] = v
        elif k.startswith("model.layers.") and (i := int(k[13:].split(".", 1)[0])) < count:
            out[f"layer-{i:02d}"][k] = v
    return out


def pick(weights, lo, hi, n):
    """The tensors of layers lo..hi-1 (of n) under a Stage's own names."""
    for k, v in weights.items():
        if k.startswith("model.layers."):
            i, rest = k[13:].split(".", 1)
            if lo <= int(i) < hi:
                yield f"layers.{int(i) - lo}.{rest}", v
        elif k.startswith("lm_head") or "hyper_connection_mixer" in k:
            if hi == n:
                yield k.removeprefix("model."), v
        elif lo == 0 and k.startswith("model.embed_tokens."):
            yield k.removeprefix("model."), v


def build(args, weights, lo, hi):
    """A stage with these weights in memory. The n-gram rows will be handed to it."""
    s = Stage(args, lo, hi)
    for l in s.layers:
        if l.ple is not None:
            l.ple.ple_embedding = Given(l.ple.ple_embedding.eos_token_id)
    mine = dict(pick(weights, lo, hi, args.num_hidden_layers))

    def packing(path, m):                    # read off the shapes, because builds mix 4, 6 and 8 bits
        if f"{path}.scales" not in mine or not hasattr(m, "to_quantized"):
            return False
        dims = m.weight.shape[-1]
        return {"group_size": dims // mine[f"{path}.scales"].shape[-1], "bits": mine[f"{path}.weight"].shape[-1] * 32 // dims}
    nn.quantize(s, class_predicate=packing)
    s.load_weights(list(mine.items()))
    s.eval()                                 # else the recurrent layers take mlx-lm's slow route for training
    mx.eval(s.parameters())
    return s
