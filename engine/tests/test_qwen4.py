"""Qwen4 with a tiny random model: split = whole, taking words back = never having seen them, and
two processes working in parallel write exactly what the plain model writes."""

import http.client
import json
import os
import random
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import mlx.core as mx
import mlx.nn as nn
from mlx.utils import tree_flatten
from mlx_lm.models.qwen4_exp.checkpoint import _FOLD_ONE
from mlx_lm.models.qwen4_exp.config import ModelArgs
from mlx_lm.models.qwen4_exp.model import Model

from pierd import qwen4
from pierd.qwen4 import worker
from pierd.qwen4.line import CHUNK, Front, Helper, Sampler, Wire, Writer
from pierd.qwen4.stage import DiskTable, Given, Grams, Stage, build, pick, read, text_args

CONFIG = dict(model_type="qwen4_moe", text_config=dict(
    hidden_size=64, num_hidden_layers=8, num_attention_heads=4, num_key_value_heads=2, head_dim=32, vocab_size=512,
    rms_norm_eps=1e-6, rope_parameters={"rope_theta": 1e7, "partial_rotary_factor": .25}, eos_token_id=3, num_experts=8,
    num_experts_per_tok=2, moe_intermediate_size=64, shared_expert_intermediate_size=64, linear_num_key_heads=2,
    linear_num_value_heads=4, linear_key_head_dim=128, linear_value_head_dim=32, linear_conv_kernel_dim=4, hc_count=4,
    hc_lowrank=16, indexer_n_heads=2, indexer_kv_heads=1, indexer_head_dim=32, indexer_budget=32, indexer_compress_ratio=4,
    ngram_size=3, heads_per_ngram=8, ngram_vocab_size_base=2000, ple_embed_dim=1024, ple_layer_ids=[2],
    output_gate_type="sigmoid"))


def tiny():
    m = Model(ModelArgs.from_dict(CONFIG))
    m.eval()
    return m


def stages(model, *cuts):
    a, w, out = model.args.text, dict(tree_flatten(model.parameters())), []
    edges = [0, *cuts, a.num_hidden_layers]
    for lo, hi in zip(edges, edges[1:]):
        s = Stage(a, lo, hi)
        s.load_weights(list(pick(w, lo, hi, a.num_hidden_layers)))
        s.eval()
        out.append(s)
    return out


def run(parts, x, **kw):
    for s in parts:
        x, _ = s(x, **kw)
    mx.eval(x, [s.state for s in parts])
    return x


def save(folder, weights):
    mx.save_safetensors(f"{folder}/model.safetensors", weights)
    Path(folder, "model.safetensors.index.json").write_text(json.dumps({"weight_map": {k: "model.safetensors" for k in weights}}))
    Path(folder, "config.json").write_text(json.dumps(CONFIG))


def shrink(model, expert_bits, bits):
    def how(path, m):
        if not hasattr(m, "to_quantized") or m.weight.shape[-1] % 64 or path.endswith("mlp.gate"):
            return False
        return {"group_size": 64, "bits": expert_bits if "switch_mlp" in path or "ngram" in path else bits}
    nn.quantize(model, class_predicate=how)


class Layers(unittest.TestCase):
    def setUp(self):
        mx.random.seed(0)
        self.m = tiny()
        mx.eval(self.m.parameters())
        self.ids = mx.random.randint(4, 512, (1, 90))

    def close(self, a, b, tol=2e-4):
        self.assertLess(mx.abs(a - b).max().item(), tol)

    def test_split_equals_whole(self):
        c, parts = self.m.make_cache(), stages(self.m, 3)
        for x in (self.ids[:, :70], self.ids[:, 70:71], self.ids[:, 71:79]):
            self.close(self.m(x, c), run(parts, x))

    def test_taking_words_back(self):
        after = mx.array([[7, 9, 11]])
        for start in (20, 61):               # below and above the sparse-attention budget
            for n in range(1, 8):
                a, b = stages(self.m, 3), stages(self.m, 3)
                for s in (a, b):
                    run(s, self.ids[:, :start])
                run(a, self.ids[:, start:start + 8], undoable=True)
                for s in a:
                    s.keep(n)
                run(b, self.ids[:, start:start + n])
                self.close(run(a, after), run(b, after))

    def test_taking_two_passes_back(self):
        after = mx.array([[7, 9, 11]])
        for start in (20, 61):
            for n in range(2, 5):
                a, b = stages(self.m, 3), stages(self.m, 3)
                for s in (a, b):
                    run(s, self.ids[:, :start])
                run(a, self.ids[:, start:start + 4], undoable=True)
                for s in a:
                    s.keep(n)                # cut a pass,
                run(a, self.ids[:, 80:83], undoable=True)
                for s in a:
                    s.keep(n - 1, drop=1)    # drop the next one, and cut the first again
                run(b, self.ids[:, start:start + n - 1])
                self.close(run(a, after), run(b, after))

    def test_marks(self):
        a = stages(self.m, 3)
        run(a, self.ids[:, :70])
        marks = [s.mark() for s in a]
        want = run(a, self.ids[:, 70:80])
        run(a, self.ids[:, 80:90])           # carrying on must not change the mark
        for _ in range(2):
            for s, m in zip(a, marks):
                s.recall(m)
            self.close(want, run(a, self.ids[:, 70:80]))

    def test_other_file_layout(self):
        """mlx-vlm's layout with 6 and 8 bits mixed, as the 6-bit builds have it."""
        shrink(self.m, 6, 8)
        out, table = {}, {}
        for k, v in tree_flatten(self.m.parameters()):
            if "ngram_embedding" in k:
                h, part = k.split("ngram_embedding.")[1].split(".")
                table[int(h), part] = v
                continue
            if k.endswith(_FOLD_ONE):
                v = v - 1
            if "layers." in k and "input_mix_weight_down" in k:
                out[k.replace("input_mix_weight_down", "block_inject_weight")], v = v[-4:], v[:-4]
            out[k] = v
        for part in ("weight", "scales", "biases"):
            t = mx.concatenate([table[h, part] for h in range(16)])
            per = -(-len(t) // 7)
            t = mx.concatenate([t, mx.zeros((per * 7 - len(t), t.shape[1]), t.dtype)])
            for i in range(7):
                out[f"model.layers.1.ple.ple_embedding.ngram_embedding.shards.{i}.{part}"] = t[i * per:(i + 1) * per]
        out["model.layers.1.ple.ple_embedding.ngram_embedding.weight_scale"] = mx.ones(1, mx.bfloat16)
        out["mtp.hyper_connection_mixer.hc_norm.weight"] = mx.ones(4)
        with tempfile.TemporaryDirectory() as d:
            save(d, {"language_model." * ("mtp" not in k) + k: mx.contiguous(v) for k, v in out.items()})
            args, words = text_args(CONFIG), self.ids[0].tolist()
            Given.rows = Grams(args, DiskTable(d, args))([], words)
            self.close(self.m.model.layers[1].ple.ple_embedding(self.ids), Given.rows, 1e-6)
            w = read(d, args)
            parts = [build(args, w, 0, 3), build(args, w, 3, 8)]
            self.assertFalse(any(m.training for p in parts for m in p.modules()))  # training mode is 10 times slower
            self.close(self.m(self.ids, self.m.make_cache()), run(parts, self.ids))


class Dice(unittest.TestCase):
    odds = mx.log(mx.array([.5, .3, .15, .05]))

    def count(self, n=6000, **kw):
        got = mx.concatenate([Sampler(1.0, seed=s, **kw)(mx.broadcast_to(self.odds, (100, 4)), 0) for s in range(n // 100)]).tolist()
        return [got.count(i) / n for i in range(4)]

    def test_fair(self):
        for got, p in zip(self.count(), (.5, .3, .15, .05)):
            self.assertAlmostEqual(got, p, delta=.025)

    def test_limits(self):
        for kw, p in ((dict(top_p=.7), .625), (dict(top_k=2), .625), (dict(min_p=.5), .625), (dict(top_k=3, top_p=.7), .55)):
            got = self.count(**kw)
            self.assertEqual(got[3], 0, kw)
            if p == .625:
                self.assertAlmostEqual(got[0], p, delta=.025)
                self.assertEqual(got[2], 0, kw)

    def test_the_guesser_rolls_the_same(self):
        s, few, x = Sampler(.8, .9, 20, seed=7), mx.array([[3, 9, 1, 30]]), mx.random.normal((200, 64)) - 30
        x[:, few[0]] = x[:, few[0]] + 30
        got = [few[0, mx.argmax(s.guess(0, 64)(x[i:i + 1, few[0]], few, i)).item()].item() for i in range(200)]
        self.assertEqual(s(x, 0).tolist(), got)


class Oracle:
    """A drafter that knows the answer, and is wrong on purpose some of the time."""
    taps, window = (5, 6), 2047

    def __init__(self, right):
        self.right, self.truth, self.starts = right, [], []

    def join(self, seen):
        return mx.concatenate([seen[i] for i in self.taps], axis=-1)

    def start(self, context, n):
        self.starts.append(context)
        assert context.shape[1] == min(n, self.window)

    def saw(self, seen, n):
        assert seen[5].shape[1] >= n

    def guess(self, word, n, pick, at):
        assert self.truth[at - 1] == word
        return [t if random.random() < self.right else 5 for t in self.truth[at:at + n]]


class TwoMacs(unittest.TestCase):
    """The helper is the real worker process, with its own empty home folder."""

    @classmethod
    def setUpClass(cls):
        mx.random.seed(1)
        random.seed(1)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir, cls.home = Path(cls.tmp.name, "model"), Path(cls.tmp.name, "home")
        cls.dir.mkdir()
        cls.home.mkdir()
        cls.m = tiny()
        shrink(cls.m, 4, 4)
        save(cls.dir, dict(tree_flatten(cls.m.parameters())))
        cls.args = text_args(CONFIG)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def truth(self, prompt, n, pick=Sampler(0)):
        c, x, out = self.m.make_cache(), mx.array([prompt]), []
        for i in range(n):
            out.append(pick(self.m(x, c)[0, -1:], i).item())
            x = mx.array([[out[-1]]])
        return out

    def helper(self):
        """Starts the helper and connects; returns (process, wire, the sizes of what it was sent)."""
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = {**os.environ, "HOME": str(self.home), "MLX_RANK": "1", "PIER_SPLIT": "[5, 3]", "PIER_REPO": "a/b", "PIER_LISTEN": str(port)}
        p = subprocess.Popen([sys.executable, "-m", "pierd.qwen4.worker"], env=env, stderr=subprocess.PIPE, text=True,
                             cwd=Path(worker.__file__).parents[2])
        self.addCleanup(lambda: (p.kill(), p.wait(), p.stderr.close()))
        for _ in range(200):
            try:
                wire = Wire(socket.create_connection(("127.0.0.1", port)))
                break
            except OSError:
                time.sleep(.1)
        worker.set_up_helper(wire, self.dir, CONFIG, self.args, 3)
        self.assertEqual(wire.recv()[0], {"ready": True})
        return p, wire

    def writer(self, front, first, drafter):
        w = read(self.dir, self.args)
        return Writer(front or Front(build(self.args, w, 0, first)), build(self.args, w, first, 8),
                      Grams(self.args, DiskTable(self.dir, self.args)), drafter)

    def check(self, writer, prompt, n=60, pick=Sampler(0), ends=(), turn=0, stop_at=None):
        want, got = self.truth(prompt, n + 8, pick), []
        if writer.drafter:
            writer.drafter.truth = want

        def show(words):
            got.extend(words)
            return stop_at is not None and len(got) >= stop_at
        stats = writer.write(prompt, n, pick, ends, show, turn)
        self.assertEqual(got, want[:len(got)])
        self.assertEqual(len(got), stats["words"])
        return got, stats

    def test_everything(self):
        p, wire = self.helper()
        prompt = mx.random.randint(4, 512, (75,)).tolist()
        for name, front in (("one Mac", None), ("two Macs", Helper(wire))):
            for right in (None, 0, .5, .9, 1):
                with self.subTest(name, right=right):
                    w = self.writer(front, 3 if front else 2, None if right is None else Oracle(right))
                    self.assertEqual(len(self.check(w, prompt)[0]), 60)
                    self.check(w, prompt, pick=Sampler(.8, .95, 20, seed=3))
                    self.assertEqual(len(self.check(w, prompt, n=1)[0]), 1)
                    got, _ = self.check(w, prompt, stop_at=7)
                    self.assertLess(len(got), 7 + 8)  # it ends with the group that reached 7 words
                    end = self.truth(prompt, 30)[20]
                    got, _ = self.check(w, prompt, ends={end})
                    self.assertEqual(got.index(end), len(got) - 1)

    def test_the_next_question_reads_only_what_is_new(self):
        _, wire = self.helper()
        for front in (None, Helper(wire)):
            w = self.writer(front, 3 if front else 2, Oracle(.7))
            talk = mx.random.randint(4, 512, (CHUNK + 90,)).tolist()
            _, s = self.check(w, talk + [8, 9], n=20, turn=len(talk))
            self.assertEqual(s["read"], len(talk) + 2)
            for _ in range(4):               # more turns than marks are kept
                before = len(talk)
                talk = talk + mx.random.randint(4, 512, (40,)).tolist()
                _, s = self.check(w, talk + [8, 9], n=20, turn=len(talk))
                self.assertEqual(s["read"], 42)
                self.assertEqual(s["read"] + before, len(talk) + 2)
            fresh = self.writer(front, 3 if front else 2, Oracle(.7))
            self.check(fresh, talk + [8, 9], n=1)
            a, b = w.drafter.starts[-1], fresh.drafter.starts[-1]  # the drafter gets the same context either way
            self.assertLess(mx.abs(a - b).max().item(), 1e-3)
            _, s = self.check(w, mx.random.randint(4, 512, (30,)).tolist(), n=20, turn=28)  # something else entirely
            self.assertEqual(s["read"], 30)

    def test_layers_are_sent_once(self):
        p, wire = self.helper()
        wire.close()
        p.wait(20)
        p, wire = self.helper()
        wire.close()
        p.wait(20)
        self.assertNotIn("download", p.stderr.read())
        stored = list(self.home.glob("Library/Caches/Pier/*/*/*.safetensors"))
        self.assertEqual(sorted(f.name for f in stored), ["embed.safetensors", "layer-00.safetensors", "layer-01.safetensors", "layer-02.safetensors"])

    def test_a_long_prompt_does_not_block(self):
        _, wire = self.helper()
        w = self.writer(Helper(wire), 3, Oracle(1))
        self.assertEqual(len(self.check(w, mx.random.randint(4, 512, (6000,)).tolist(), n=5)[0]), 5)


class Memory(unittest.TestCase):
    def test_nothing_stays_behind(self):
        """However long the questions and answers were, only the conversations kept on purpose stay."""
        mx.random.seed(2)
        a, b = stages(tiny(), 3)
        w = Writer(Front(a), b, lambda before, ids: None)

        def ask(n, turn):
            w.write([5 + i % 400 for i in range(n)], 12, Sampler(0), (), lambda new: False, turn)
            return mx.get_active_memory(), mx.get_cache_memory()
        first = ask(50, 0)[0]
        for n in (900, 60, 1500, 333, 1100):
            held, spare = ask(n, 0)
            self.assertLess(abs(held - first), 1e6)
            self.assertLess(spare, 1e6)
        kept = max(ask(n, n - 4)[0] for n in (1500, 1501, 1502))
        for n in (700, 1503, 400, 1504, 1505):
            self.assertLess(ask(n, n - 4)[0], kept * 1.02)


class Api(unittest.TestCase):
    """Both worker processes as pierd starts them, asked over HTTP."""

    @classmethod
    def setUpClass(cls):
        from tokenizers import Tokenizer, models, pre_tokenizers
        from transformers import PreTrainedTokenizerFast
        mx.random.seed(2)
        cls.tmp = tempfile.TemporaryDirectory()
        home = Path(cls.tmp.name)
        folder = home / "hub/models--test--tiny/snapshots/abc"
        folder.mkdir(parents=True)
        (home / "hub/models--test--tiny/refs").mkdir()
        (home / "hub/models--test--tiny/refs/main").write_text("abc")
        m = tiny()
        shrink(m, 4, 4)
        save(folder, dict(tree_flatten(m.parameters())))
        tok = Tokenizer(models.WordLevel({**{f"w{i}": i for i in range(508)}, "<think>": 508, "</think>": 509, "<end>": 3 + 507, "<unk>": 511}, "<unk>"))
        tok.pre_tokenizer = pre_tokenizers.WhitespaceSplit()
        fast = PreTrainedTokenizerFast(tokenizer_object=tok, eos_token="<end>", unk_token="<unk>")
        fast.add_special_tokens({"additional_special_tokens": ["<think>", "</think>"]})
        fast.chat_template = ("{% for m in messages %}w1 {{ m.role == 'user' and 'w2' or 'w4' }} {{ m.content }} w5 {% endfor %}"
                              "{% if add_generation_prompt %}w1 w4 <think>{% if enable_thinking is defined and not enable_thinking %} </think>{% endif %}{% endif %}")
        fast.save_pretrained(folder)
        ports = []
        for _ in range(2):
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                ports.append(s.getsockname()[1])
        cls.port, env = ports[0], {**os.environ, "HOME": str(home), "HF_HUB_CACHE": str(home / "hub"), "HF_HUB_OFFLINE": "1", "PIER_REPO": "test/tiny",
                                   "PIER_SPLIT": "[5, 3]", "PIER_LISTEN": str(ports[1]), "PIER_NEXT": str(ports[1]), "PIER_SHARD_PORT": str(ports[0])}
        cls.logs = [open(home / f"{r}.log", "w+") for r in (0, 1)]
        cls.procs = []
        for rank in (1, 0):
            cls.procs.append(subprocess.Popen([sys.executable, "-m", "pierd.qwen4.worker"], env={**env, "MLX_RANK": str(rank)},
                                              stderr=cls.logs[rank], cwd=Path(worker.__file__).parents[2]))
            time.sleep(3 if rank else 0)     # pierd's tunnel keeps trying; here the helper just goes first
        for _ in range(300):
            if "rank 0: layers 3-7" in cls.log(0) or cls.procs[1].poll() is not None:
                break
            time.sleep(.1)

    @classmethod
    def log(cls, rank):
        return Path(cls.logs[rank].name).read_text()

    @classmethod
    def tearDownClass(cls):
        for p in cls.procs:
            p.kill()
            p.wait()
        for f in cls.logs:
            f.close()
        cls.tmp.cleanup()

    def ask(self, text="w7 w8 w9", **kw):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.request("POST", "/v1/chat/completions", json.dumps({"messages": [{"role": "user", "content": text}], "seed": 1, "max_tokens": 40, **kw}))
        r = c.getresponse()
        return r.status, r.read().decode()

    def test_streamed_and_whole_answers_agree(self):
        self.assertIn("rank 0: layers 3-7", self.log(0))
        self.assertIn("rank 1: layers 0-2", self.log(1))
        for think in (True, False):
            kw = {"chat_template_kwargs": {"enable_thinking": think}}
            status, whole = self.ask(**kw)
            self.assertEqual(status, 200, whole)
            message = json.loads(whole)["choices"][0]["message"]
            parts = {"content": "", "reasoning": ""}
            for line in self.ask(stream=True, **kw)[1].splitlines():
                if line.startswith("data: {"):
                    for k, v in json.loads(line[6:])["choices"][0]["delta"].items():
                        if k in parts:
                            parts[k] += v
            self.assertEqual(parts["content"], message["content"])
            self.assertEqual(parts["reasoning"], message.get("reasoning", ""))
            self.assertTrue(message["reasoning"] if think else message["content"])

    def test_stop_strings(self):
        kw = {"chat_template_kwargs": {"enable_thinking": False}}
        full = json.loads(self.ask(**kw)[1])["choices"][0]["message"]["content"]
        stop = full.split()[8]
        got = json.loads(self.ask(stop=stop, **kw)[1])["choices"][0]
        self.assertEqual((got["message"]["content"], got["finish_reason"]), (full[:full.index(stop)], "stop"))

    def test_too_long(self):
        status, body = self.ask("w7 " * (worker.MOST_WORDS + 1))
        self.assertEqual(status, 500)
        self.assertIn("too long", body)
        self.assertEqual(self.ask()[0], 200)  # and it still answers


class Plan(unittest.TestCase):
    GB = 10**9

    def plan(self, each, main_free, helper_free, spread=False, helper=True, layers=40):
        need = {"layers": layers, "layer_bytes": int(each * self.GB), "embed_bytes": int(.5 * self.GB),
                "head_bytes": int(.5 * self.GB), "table_bytes": 16 * self.GB}
        m1 = {"free": helper_free * self.GB, "budget": 12.7 * self.GB, "speed": 68}
        return qwen4.plan(need, {"free": main_free * self.GB, "budget": 26.8 * self.GB, "speed": 153}, m1 if helper else None, spread)

    def test_alone_when_it_fits(self):
        self.assertEqual(self.plan(.49, 26, 10), 0)
        self.assertEqual(self.plan(.49, 26, 10, spread=True), 10)

    def test_two_when_it_does_not(self):
        self.assertEqual(self.plan(.71, 26, 10.7), 10)
        self.assertGreater(self.plan(.49, 15, 10), 10)   # a busy main Mac hands over more
        self.assertLess(self.plan(.71, 24, 6), 12)       # a busy helper takes less

    def test_too_big(self):
        with self.assertRaisesRegex(RuntimeError, "Too big"):
            self.plan(.71, 26, 10, helper=False)
        with self.assertRaisesRegex(RuntimeError, "Too big"):
            self.plan(1.2, 26, 12)


if __name__ == "__main__":
    unittest.main()
