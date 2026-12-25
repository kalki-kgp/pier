"""Model catalogue (everything tagged MLX on Hugging Face), local cache, and downloads.

Downloads run in a child process so they can be cancelled by killing it; progress is the
size of the repo's blob directory against the total the Hub reports.
"""

import fnmatch
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from huggingface_hub import HfApi, scan_cache_dir
from huggingface_hub.constants import HF_HUB_CACHE

from . import hardware, qwen4

api = HfApi()

_DTYPE_BYTES = {"F64": 8, "I64": 8, "U64": 8, "F32": 4, "I32": 4, "U32": 4, "BF16": 2, "F16": 2,
                "I16": 2, "U16": 2, "F8_E4M3": 1, "F8_E5M2": 1, "I8": 1, "U8": 1, "BOOL": 1}

# What a model needs from its repo, and what its drafter does.
WANTED = ["*.json", "*.safetensors", "*.py", "*.model", "*.tiktoken", "*.txt", "*.jinja"]
DRAFTER_WANTED = ["*.safetensors", "*.json"]
CHATS = (None, "text-generation", "image-text-to-text", "any-to-any")  # and not embeddings, rerankers, speech
LIBRARIES = (None, "mlx", "mlx-lm", "mlx-vlm", "transformers")  # others have a file format of their own

_search_cache: dict[str, tuple[float, list]] = {}
_size_cache: dict[str, int] = {}


def checked(repo) -> str:
    """The name, if it is one: it becomes part of a path, and some of those get deleted."""
    if not isinstance(repo, str) or not re.fullmatch(r"[A-Za-z0-9_][\w.-]*/[A-Za-z0-9_][\w.-]*", repo, re.ASCII):
        raise ValueError(f"{repo!r} isn't the name of a model")
    return repo


def _repo_dir(repo: str) -> Path:
    return Path(HF_HUB_CACHE) / ("models--" + repo.replace("/", "--"))


def _weights_bytes(safetensors, config: dict | None) -> int | None:
    """Weight bytes from the Hub's parameter counts. The Hub counts quantized weights as
    unpacked parameters (tagged U32), so they cost bits/8 each plus a bf16 scale and bias
    per group, read from the repo's quantization config."""
    if not safetensors or not getattr(safetensors, "parameters", None):
        return None
    q = (config or {}).get("quantization") or (config or {}).get("quantization_config") or {}
    bits, group = q.get("bits"), q.get("group_size") or 64
    total = 0.0
    for dtype, n in safetensors.parameters.items():
        if dtype == "U32" and bits:
            total += n * (bits / 8 + 4 / group)
        else:
            total += n * _DTYPE_BYTES.get(dtype, 2)
    return int(total)


def _fill_config(found) -> None:
    """The Hub's list has only part of each config. Read the repo's own where that isn't enough
    (small, fetched in parallel, cached by the hub client)."""
    from concurrent.futures import ThreadPoolExecutor
    from huggingface_hub import hf_hub_download

    def needs(m):
        cfg = m.config or {}
        params = getattr(m.safetensors, "parameters", None) or {}
        packed = cfg.get("quantization") or cfg.get("quantization_config")
        return not cfg.get("model_type") or qwen4.is_qwen4(cfg) or "U32" in params and not packed

    def fetch(m):
        try:
            with open(hf_hub_download(m.id, "config.json")) as f:
                cfg = json.load(f)
            m.config = {**(m.config or {}), **cfg}
        except Exception:
            pass

    todo = [m for m in found if needs(m)]
    if todo:
        with ThreadPoolExecutor(16) as pool:
            list(pool.map(fetch, todo))


def model_type(repo: str) -> str | None:
    try:
        from huggingface_hub import hf_hub_download
        with open(hf_hub_download(repo, "config.json")) as f:
            return json.load(f).get("model_type")
    except Exception:
        return None


def runs(config: dict) -> bool:
    """Whether mlx-lm knows this architecture; speech, image and search models it doesn't."""
    try:
        from importlib.util import find_spec
        from mlx_lm.models import model_package
        return find_spec(f"mlx_lm.models.{model_package(config)}") is not None
    except (ImportError, KeyError, AttributeError):
        return False


_split_cache: dict[str, bool] = {}


def splittable(mtype: str | None) -> bool:
    """Whether this architecture can run across Macs: Qwen4 its own way (qwen4/), the others when
    mlx-lm can pipeline them, which shows in a class built on PipelineMixin."""
    if not mtype:
        return False
    if qwen4.is_qwen4({"model_type": mtype}):
        return True
    if mtype not in _split_cache:
        try:
            import importlib
            from mlx_lm.layers.distributed import PipelineMixin
            from mlx_lm.models import model_package
            import sys
            mod = importlib.import_module(f"mlx_lm.models.{model_package({'model_type': mtype})}.model")
            # A family can reuse another's classes (qwen3_5_moe builds on qwen3_5), so look in
            # every module along the Model class's ancestry.
            mods = {sys.modules[c.__module__] for c in getattr(mod, "Model", object).__mro__
                    if c.__module__.startswith("mlx_lm.models")} | {mod}
            _split_cache[mtype] = any(isinstance(v, type) and issubclass(v, PipelineMixin) and v is not PipelineMixin
                                      for m in mods for v in vars(m).values())
        except Exception:
            _split_cache[mtype] = False
    return _split_cache[mtype]


def fit(size_bytes: int | None, budget: int) -> str:
    """'fits' / 'tight' / 'too_big' against this Mac's Metal working-set budget.
    The model needs headroom beyond its weights for the KV cache and activations."""
    if not size_bytes:
        return "unknown"
    if size_bytes * 1.15 <= budget:
        return "fits"
    if size_bytes <= budget:
        return "tight"
    return "too_big"


def place(memory: int | None, can_split: bool, macs: list[dict], most: int | None = None) -> dict:
    """Where a model would run. `macs` are {id, name, budget, speed}, this Mac first. `fit` is
    'together' when it takes several, `most` at the most; `on` names the Mac when it isn't this one; `best` is the id
    of the Mac to download it to."""
    fits = [fit(memory, m["budget"]) for m in macs]
    for verdict in ("unknown", "fits", "tight"):
        good = [m for m, f in zip(macs, fits) if f == verdict]
        if good:
            best = max(good, key=lambda m: (m["speed"], m["budget"]))
            return {"fit": verdict, "on": None if macs[0] in good else best["name"], "best": best["id"]}
    team = macs[:1] + sorted(macs[1:], key=lambda m: -m["budget"])[:most and most - 1]
    if can_split and len(team) > 1 and fit(memory, sum(m["budget"] for m in team)) == "fits":
        return {"fit": "together", "on": None, "best": max(team, key=lambda m: m["budget"])["id"]}
    return {"fit": "too_big", "on": None, "best": macs[0]["id"]}


def _find(query: str, limit: int) -> list:
    """Models on the Hub tagged MLX, most downloaded first, with the one whose full name was typed on top."""
    more = ["safetensors", "config", "downloads", "likes", "library_name", "pipeline_tag", "gated"]
    query = re.sub(r"^(https?://)?(www\.)?huggingface\.co/", "", query.strip()).strip("/")
    query = "/".join(query.split("/")[:2])   # a page inside the model's, like /tree/main
    found = list(api.list_models(filter="mlx", search=query or None, sort="downloads", limit=limit, expand=more))
    if "/" in query and query.lower() not in {m.id.lower() for m in found}:
        try:
            found.insert(0, api.model_info(checked(query), expand=more))
        except Exception:
            pass                             # no such model, or half a name
    return found


def search(query: str, macs: list[dict], limit: int = 60) -> list[dict]:
    """What matches, with where it would run. No query means the popular ones that can run here."""
    key = f"{query}|{limit}"
    hit = _search_cache.get(key)
    if hit and time.time() - hit[0] < 300:
        rows = hit[1]
    else:
        found = [m for m in _find(query, limit if query.strip() else 2 * limit) if m.library_name in LIBRARIES and m.pipeline_tag in CHATS
                 and not re.search("embed|rerank", m.id, re.I)]  # some are tagged as if they could chat
        _fill_config(found)
        rows = []
        for m in found:
            config = m.config or {}
            archs = config.get("architectures") or []
            if archs and not any(a.endswith(("ForCausalLM", "ForConditionalGeneration")) for a in archs):
                continue
            if not config.get("model_type") or not runs(config):
                continue
            size = _weights_bytes(m.safetensors, config)
            if size:
                _size_cache[m.id] = size
            rows.append({"repo": m.id, "size_bytes": size, "downloads": m.downloads or 0, "likes": m.likes or 0,
                         "gated": bool(m.gated), "splittable": splittable(config["model_type"]),
                         "most_macs": qwen4.MACS if qwen4.is_qwen4(config) else None,
                         "memory_bytes": qwen4.guess_memory(size, config) if size and qwen4.is_qwen4(config) else size})
        _search_cache[key] = (time.time(), rows)
    rows = [{**r, **place(r["memory_bytes"], r["splittable"], macs, r["most_macs"])} for r in rows]
    return rows if query.strip() else [r for r in rows if r["fit"] in ("fits", "tight", "together") and not r["gated"]]


_thinks: dict[str, bool] = {}


def thinks(snapshot: Path) -> bool:
    """Whether its thinking can be turned on and off, which shows in the chat template."""
    key = str(snapshot)
    if key not in _thinks:
        _thinks[key] = False
        for name in ("chat_template.jinja", "chat_template.json", "tokenizer_config.json"):
            try:
                _thinks[key] = _thinks[key] or "enable_thinking" in (snapshot / name).read_text()
            except OSError:
                pass
    return _thinks[key]


def list_local() -> list[dict]:
    """Repos in the HF cache that look like complete MLX language models."""
    try:
        info = scan_cache_dir()
    except Exception:
        return []
    budget = hardware.gpu_budget_bytes()
    out = []
    for repo in info.repos:
        if repo.repo_type != "model" or repo.repo_id in downloads.active:
            continue
        rev = max(repo.revisions, key=lambda r: r.last_modified, default=None)
        if rev is None:
            continue
        names = {f.file_name for f in rev.files}
        if "config.json" not in names or not any(n.endswith(".safetensors") for n in names):
            continue
        if not any(n.startswith("tokenizer") for n in names):
            continue  # audio/vision-only checkpoints (whisper, mimi) ship no tokenizer
        if not _complete(rev.snapshot_path, names):
            continue  # a cancelled download leaves some shards behind
        size = sum(f.size_on_disk for f in rev.files if f.file_name.endswith(".safetensors"))
        try:
            config = json.loads((rev.snapshot_path / "config.json").read_text())
        except Exception:
            continue
        if not runs(config):
            continue
        # Qwen4 leaves a large table on the SSD, so it needs less memory than its files are big.
        need = qwen4.needs(rev.snapshot_path) if qwen4.is_qwen4(config) else None
        helper = qwen4.drafter(config)
        memory = qwen4.memory_bytes(need) if need else size
        out.append({"repo": repo.repo_id, "size_bytes": size, "disk_bytes": repo.size_on_disk,
                    "memory_bytes": memory, "splittable": splittable(config.get("model_type")), "qwen4": need,
                    "most_macs": qwen4.MACS if need else None,
                    "fit": fit(memory, budget), "path": str(rev.snapshot_path), "thinks": thinks(rev.snapshot_path),
                    "drafter": helper and helper[0]})
    return sorted(out, key=lambda m: m["repo"].lower())


def _complete(snapshot: Path, names: set[str]) -> bool:
    index = snapshot / "model.safetensors.index.json"
    if not index.exists():
        return True
    try:
        shards = set(json.loads(index.read_text())["weight_map"].values())
    except Exception:
        return False
    return shards <= names


def delete(repo: str) -> None:
    found = {m["repo"]: m["drafter"] for m in list_local()}
    _remove(checked(repo))
    helper = found.pop(repo, None)
    if helper and helper not in found.values() and not downloads.active:
        # it came with the model, and no other one here needs it
        _remove(helper)
    if qwen4.kept_at(repo).exists():
        shutil.rmtree(qwen4.kept_at(repo))


def _remove(repo: str) -> None:
    """The hub library keeps big files in one place for all models, with links in each model's
    folder. Its own delete knows which of them nobody else needs."""
    folder = _repo_dir(repo)
    if not folder.exists():
        return
    cache = scan_cache_dir()
    for r in cache.repos:
        if r.repo_type == "model" and r.repo_id == repo:
            cache.delete_revisions(*(v.commit_hash for v in r.revisions)).execute()
    if folder.exists():                      # parts of an unfinished download
        shutil.rmtree(folder)


OFFLINE = "Lost the connection to Hugging Face. Download it again, it keeps the files it has"
WAITING = "Waiting for the internet"
PATIENCE = 6 * 3600                          # how long it waits for the internet to come back
STALLED = 300                                # nothing arrived for this long: start the file over


class Downloads:
    def __init__(self):
        self.active: dict[str, dict] = {}
        self.lock = threading.Lock()
        self.kept: Path | None = None        # the unfinished ones, for the next start of Pier

    def carry_on(self, kept: Path) -> None:
        """Goes on with what was downloading when Pier quit."""
        self.kept = kept
        try:
            repos = json.loads(kept.read_text())
        except (OSError, ValueError):
            return
        for repo in repos:
            try:
                self.start(repo)
            except ValueError:
                pass

    def _keep(self) -> None:
        if self.kept:
            self.kept.write_text(json.dumps([r for r, j in self.active.items() if j["state"] in ("starting", "downloading")]))

    def start(self, repo: str) -> None:
        checked(repo)
        with self.lock:
            state = self.active.get(repo, {}).get("state")
            if state == "cancelled":         # its files are being removed
                raise ValueError("Still cancelling. Try again in a moment")
            if state and state != "failed":
                return
            self.active[repo] = {"repo": repo, "total": _size_cache.get(repo), "done": 0,
                                 "state": "starting", "error": None, "seconds_left": None, "proc": None,
                                 "parts": [repo], "had": 0}
            self._keep()
        threading.Thread(target=self._run, args=(repo,), daemon=True).start()

    def cancel(self, repo: str) -> None:
        with self.lock:
            job = self.active.get(repo)
        if job and job["state"] in ("starting", "downloading"):
            job["state"] = "cancelled"
            self._keep()
            if job["proc"]:
                job["proc"].kill()

    def snapshot(self) -> list[dict]:
        with self.lock:
            return [{k: v for k, v in j.items() if k not in ("proc", "new", "parts", "had")} for j in self.active.values()
                    if j["state"] != "cancelled"]

    def _run(self, repo: str) -> None:
        job = self.active[repo]
        try:
            news, wasted = time.time(), 0    # when a file was last finished, and tries that lost a half one
            while True:
                try:
                    self._fetch(repo, job)
                    break
                except Exception as e:
                    problem = _plain(str(e) if isinstance(e, RuntimeError) else f"{type(e).__name__}: {e}")
                    finished = sum(_dir_bytes(_repo_dir(name) / "blobs") for name in job["parts"])
                    if finished > job["had"]:
                        news, wasted = time.time(), 0
                    elif job["done"] > job["had"]:
                        wasted += 1
                    job["had"] = job["done"] = finished
                    if job["state"] == "cancelled" or problem != OFFLINE or wasted > 10 or time.time() - news > PATIENCE:
                        raise RuntimeError(problem) from e
                    job["error"], job["seconds_left"] = WAITING, None
                    for _ in range(20):
                        if job["state"] != "cancelled":
                            time.sleep(0.5)
        except Exception as e:
            if job["state"] != "cancelled":
                job["state"], job["error"] = "failed", str(e)
        finally:
            with self.lock:
                self._keep()
            if job["state"] != "cancelled":
                time.sleep(1.5)              # let the UI see the final state before the row turns local
            with self.lock:
                if self.active.get(repo) is job and job["state"] != "failed":
                    del self.active[repo]

    def _fetch(self, repo: str, job: dict) -> None:
        parts = [(repo, None, WANTED)]
        if extra := qwen4.drafter(_config(repo)):  # its helper, so the first start needs no internet
            parts.append((*extra, DRAFTER_WANTED))
        job["parts"] = [name for name, _, _ in parts]
        job["total"] = sum(s.size or 0 for name, revision, wanted in parts
                           for s in api.model_info(name, revision=revision, files_metadata=True).siblings
                           if any(fnmatch.fnmatch(s.rfilename, w) for w in wanted))

        folders = [_repo_dir(name) / "blobs" for name, _, _ in parts]
        job.setdefault("new", [name for (name, _, _), d in zip(parts, folders) if _dir_bytes(d) < 50e6])  # nothing but small files
        _drop_halves(folders)
        others = _halves(folders)
        had = min(job["total"], sum(_dir_bytes(d) for d in folders))
        job["had"], job["done"], free = had, had, hardware.disk_free_bytes()
        if (left := job["total"] - job["done"]) > free - 2 * 1024**3:
            raise RuntimeError(f"Not enough space: it needs {left / 1e9:.1f} GB more and {free / 1e9:.1f} GB is free")
        if job["state"] == "cancelled":
            return
        proc = subprocess.Popen([sys.executable, "-m", "pierd.download", json.dumps(parts)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        job["proc"] = proc
        if job["state"] == "cancelled":      # just now
            proc.kill()
            return
        job["state"] = "downloading"
        said: list[str] = []                 # read all along: a full pipe would stop the download
        threading.Thread(target=lambda: said.extend(proc.stderr), daemon=True).start()

        def count():
            for line in proc.stdout:
                now = min(job["total"], had + int(line))
                if now > job["done"]:
                    job["done"], job["error"] = now, None
        threading.Thread(target=count, daemon=True).start()
        subprocess.Popen(["caffeinate", "-i", "-w", str(proc.pid)])  # a big one takes longer than a Mac stays awake
        seen = [(time.time(), job["done"])]
        news, before = time.time(), job["done"]
        while proc.poll() is None:
            time.sleep(0.5)
            if job["done"] != before or job["done"] >= job["total"]:  # at the end it only checks the files
                news, before = time.time(), job["done"]
            elif time.time() - news > STALLED:   # the hub library can wait forever on a dead connection
                proc.kill()
                proc.wait()
                _drop_halves(folders, others)
                raise RuntimeError(OFFLINE)
            elif time.time() - news > 15:
                job["error"] = WAITING
            seen = [*seen[-59:], (time.time(), job["done"])]
            rate = (seen[-1][1] - seen[0][1]) / (seen[-1][0] - seen[0][0])
            job["seconds_left"] = int((job["total"] - job["done"]) / rate) if rate > 0 and len(seen) > 20 else None
        if job["state"] == "cancelled":
            for name in job["new"]:          # nobody would find these parts again
                _remove(name)
            _drop_halves(folders, others)
            return
        if proc.returncode != 0:
            _drop_halves(folders, others)
            raise RuntimeError("".join(said) or f"exit {proc.returncode}")
        _drop_halves(folders)
        job["done"], job["state"] = job["total"], "done"


def _config(repo: str) -> dict:
    from huggingface_hub import hf_hub_download
    return json.loads(Path(hf_hub_download(repo, "config.json")).read_text())


def _plain(problem: str, code: int | None = None) -> str:
    """What to tell a person when a download fails."""
    # The hub library and its transfer part (CAS) each have their own words for no internet.
    if re.search(r"Connect(ion)?(Error|Timeout)|ReadTimeout|WriteTimeout|RemoteProtocolError|NameResolution|LocalEntryNotFound|"
                 r"CAS service|reqwest|dns error|IncompleteRead|error sending request|(429|50[0234]) ", problem, re.I):
        return OFFLINE
    if "GatedRepo" in problem:
        return "Its maker wants you to accept their terms on huggingface.co first, and Pier can't sign in there yet"
    if "RepositoryNotFound" in problem or "EntryNotFound" in problem:
        return "Hugging Face doesn't have this model any more"
    if "No space left" in problem:
        return "This Mac's disk is full"
    last = (problem.strip().splitlines() or [f"exit {code}"])[-1]
    return last.removeprefix("RuntimeError: ")


def _halves(folders: list[Path]) -> set[Path]:
    return {f for d in folders for f in d.glob("*.incomplete")}


def _drop_halves(folders: list[Path], others: set[Path] | None = None) -> None:
    """Half-written files, which the hub library never goes on with: all but `others`, or the ones
    nobody has written to for a minute (another program may be getting the same model)."""
    for f in _halves(folders) - (others or set()):
        try:
            if others is not None or time.time() - f.stat().st_mtime > 60:
                f.unlink()
        except FileNotFoundError:
            pass


def _dir_bytes(path: Path) -> int:
    """The finished files in a model's folder."""
    return sum(f.stat().st_size for f in path.glob("*") if not f.name.endswith(".incomplete") and f.exists())


downloads = Downloads()


def dismiss_failed(repo: str) -> None:
    with downloads.lock:
        job = downloads.active.get(repo)
        if job and job["state"] == "failed":
            del downloads.active[repo]
