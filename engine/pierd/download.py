"""Downloads models in a process of its own, so it can be stopped at any moment:
`python -m pierd.download '[["name/model", null, ["*.json", …]], …]'`

Prints how many bytes have arrived, twice a second. The files on disk can't tell: the hub library
keeps up to hundreds of megabytes in memory before it writes them."""

import json
import os
import sys
import threading
import time

from huggingface_hub import snapshot_download
from tqdm.auto import tqdm

bars: list[tqdm] = []


class Bar(tqdm):
    """Counts and shows nothing."""

    def __init__(self, *args, **kw):
        kw.pop("name", None)
        super().__init__(*args, **{**kw, "file": open(os.devnull, "w"), "disable": False})
        if self.unit == "B":
            bars.append(self)

    def display(self, *_, **__):
        return True


def arrived() -> int:
    # Each round has two: bytes received, and bytes put together into files. Parts another model
    # already has are never received, and the second one lags behind.
    return int(sum(max(b.n for b in bars[i:i + 2]) for i in range(0, len(bars), 2)))


def report():
    while True:
        try:
            print(arrived(), flush=True)
        except OSError:                      # Pier is gone, and nobody would see this finish
            os._exit(1)
        time.sleep(0.5)


if __name__ == "__main__":
    threading.Thread(target=report, daemon=True).start()
    for name, revision, wanted in json.loads(sys.argv[1]):
        big = [w for w in wanted if w.endswith(".safetensors")]
        snapshot_download(name, revision=revision, allow_patterns=wanted, ignore_patterns=big, tqdm_class=Bar)
        # One after another: a file cut off halfway starts over, so only one may be halfway. Each is
        # fetched in many pieces at once, which is as fast.
        snapshot_download(name, revision=revision, allow_patterns=big, max_workers=1, tqdm_class=Bar)
