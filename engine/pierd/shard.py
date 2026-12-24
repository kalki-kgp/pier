"""One rank of a model split across Macs (pipeline parallel over mx.distributed).

Started by pierd with MLX_RANK, MLX_HOSTFILE (ring backend), PIER_SPLIT (layers per rank,
rank 0 first) and PIER_SHARD_PORT. Rank 0 serves mlx-lm's OpenAI server on 127.0.0.1;
pierd proxies /v1 to it. The other ranks follow rank 0's requests.

mlx-lm's own sharded_load splits layers evenly and needs model.safetensors.index.json;
this one takes the memory-weighted split and also handles single-file checkpoints.
"""

import json
import os
import re
import sys
import threading
from pathlib import Path

import mlx.core as mx
from huggingface_hub import HfApi, snapshot_download, try_to_load_from_cache
from huggingface_hub.constants import HF_HUB_CACHE
from mlx_lm import server
from mlx_lm.utils import _download, load_model, load_tokenizer

META = ["*.json", "*.py", "tokenizer.model", "*.tiktoken", "tiktoken.model", "*.txt", "*.jsonl", "*.jinja"]


def on_disk(repo: str, files: dict[str, str]) -> int:
    """Bytes of these weight files ({name: sha256}) already here, finished or not. Counted from
    the files themselves: huggingface_hub's own progress bars report some bytes twice."""
    blobs = Path(HF_HUB_CACHE) / ("models--" + repo.replace("/", "--")) / "blobs"
    total = 0
    for sha in files.values():
        try:
            total += (blobs / sha).stat().st_size
        except OSError:
            # What is really written: a partial file can be sparse, and an old one can linger.
            total += max((p.stat().st_blocks * 512 for p in blobs.glob(f"{sha}*.incomplete")), default=0)
    return total


def fetch(repo, who, files=None):
    """Download the weight files this rank needs (all when None), reporting progress for pierd."""
    if files and all(Path(try_to_load_from_cache(repo, f) or "/-").exists() for f in files):
        return
    infos = {f.rfilename: f for f in HfApi().model_info(repo, files_metadata=True).siblings
             if f.rfilename.endswith(".safetensors")}
    files = {f: infos[f].lfs.sha256 for f in (files or infos)}
    total = sum(infos[f].size or 0 for f in files)
    finished = threading.Event()

    def report():
        while True:
            print(f"{who}: download {min(total, on_disk(repo, files))} of {total}", file=sys.stderr, flush=True)
            if finished.wait(1):
                return
    threading.Thread(target=report, daemon=True).start()
    try:
        snapshot_download(repo, allow_patterns=sorted(files))
    finally:
        finished.set()


def sharded_load(repo, pipeline_group=None, tensor_group=None, return_config=False, *,
                 tokenizer_config=None, trust_remote_code=False):
    group = pipeline_group or mx.distributed.init()
    split = json.loads(os.environ["PIER_SPLIT"])
    model_path = _download(repo, allow_patterns=META)

    model, config = load_model(model_path, lazy=True, strict=False)
    if not (hasattr(model, "model") and hasattr(model.model, "pipeline")):
        raise ValueError(f"{config.get('model_type')} models can't be split across Macs yet")
    model.model.pipeline(group, split=split)
    start, end = model.model.start_idx, model.model.end_idx

    index = model_path / "model.safetensors.index.json"
    if index.exists():
        # Only fetch the files holding this rank's layers (plus embeddings / head).
        files = set()
        for key, f in json.loads(index.read_text())["weight_map"].items():
            m = re.search(r"(?:^|\.)layers\.(\d+)\.", key)
            if m is None or start <= int(m.group(1)) < end:
                files.add(f)
        fetch(repo, f"rank {group.rank()}", files)
    else:
        fetch(repo, f"rank {group.rank()}")

    tokenizer = load_tokenizer(model_path, tokenizer_config or {"trust_remote_code": False},
                               eos_token_ids=config.get("eos_token_id", None))
    model, _ = load_model(model_path, lazy=True, strict=False)
    model.model.pipeline(group, split=split)
    mx.eval(model.parameters())
    print(f"rank {group.rank()}: layers {start}-{end - 1}, "
          f"{mx.get_active_memory() / 1e9:.2f} GB", file=sys.stderr, flush=True)
    mx.eval(mx.distributed.all_sum(mx.array(1.0), stream=mx.cpu))  # everyone loaded
    return (model, tokenizer, config) if return_config else (model, tokenizer)


def main():
    group = mx.distributed.init(backend="ring", strict=True)
    print(f"rank {group.rank()} of {group.size()} connected", file=sys.stderr, flush=True)
    server.sharded_load = sharded_load
    sys.argv = ["mlx_lm.server", "--model", os.environ["PIER_REPO"], "--pipeline",
                "--host", "127.0.0.1", "--port", os.environ.get("PIER_SHARD_PORT", "52510")]
    server.main()


if __name__ == "__main__":
    main()
