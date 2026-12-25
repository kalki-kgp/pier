"""Getting model files from Hugging Face from inside a shard process, with progress for pierd."""

import sys
import threading
from pathlib import Path

from huggingface_hub import HfApi, snapshot_download, try_to_load_from_cache
from huggingface_hub.constants import HF_HUB_CACHE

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
