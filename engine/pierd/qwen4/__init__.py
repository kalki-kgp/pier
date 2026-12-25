"""Qwen4 (model type qwen4_moe) on one Mac or two.

Its n-gram table (a third of the file) stays on the SSD, a small drafter guesses words ahead, and
when the model doesn't fit on the fastest Mac, a second one takes the first layers and the two
work in parallel (line.py). This file only decides who does what, so pierd can import it cheaply.
"""

import json
import math
import re
import struct
from pathlib import Path

CACHE = Path.home() / "Library/Caches/Pier"  # layers a helper was sent


def kept_at(repo: str) -> Path:
    """Where this Mac keeps the layers of a model that is on another Mac."""
    return CACHE / re.sub(r"[^A-Za-z0-9._-]", "-", repo)


def kept_bytes(repo: str) -> int:
    return sum(f.stat().st_size for f in kept_at(repo).glob("*/*.safetensors"))


# The drafter made for each size of the family, by (hidden size, layers): repo and revision.
# Other sizes run without one.
DRAFTERS = {(2048, 40): ("incoai/Qwen4-35B-A3B-DFlash2", "c5a9152602aa9af9165e518f1df3aa09688217fe")}
DRAFTER_BYTES = int(0.5e9)  # in memory, at 4 bits
ROOM = int(1.5e9)           # for the conversation and working memory, on each Mac
MACS = 2                    # how many can work at once
FIRST_LAYERS = 2            # the n-gram layer is among these, and the main Mac feeds it


def is_qwen4(config: dict) -> bool:
    return config.get("model_type") in ("qwen4_moe", "qwen4_exp")  # one architecture, two names


_needs: dict[str, dict] = {}


def needs(folder: Path) -> dict:
    """Bytes this model takes in memory, from the headers of its files: per layer, and for the rest."""
    key = str(folder)
    if key not in _needs:
        layers: dict[int, int] = {}
        embed = head = table = 0
        for file in Path(folder).glob("*.safetensors"):
            with open(file, "rb") as f:
                header = json.loads(f.read(struct.unpack("<Q", f.read(8))[0]))
            for name, t in header.items():
                if name == "__metadata__" or name.startswith(("vision_tower.", "mtp.", "model.visual.")):
                    continue
                size = t["data_offsets"][1] - t["data_offsets"][0]
                if "ngram_embedding" in name:
                    table += size
                elif ".layers." in name:
                    i = int(name.split(".layers.")[1].split(".")[0])
                    layers[i] = layers.get(i, 0) + size
                elif "embed_tokens" in name:
                    embed += size
                else:
                    head += size
        _needs[key] = {"layers": len(layers), "layer_bytes": max(layers.values(), default=0), "embed_bytes": embed,
                       "head_bytes": head, "table_bytes": table}
    return _needs[key]


def guess_memory(size: int, config: dict) -> int:
    """memory_bytes for a model that isn't downloaded: its size less the table, which stays on the SSD."""
    args, packed = config.get("text_config") or config, config.get("quantization") or config.get("quantization_config") or {}
    own = next((v for k, v in packed.items() if "ngram_embedding" in k and isinstance(v, dict)), packed)
    each = own["bits"] / 8 + 4 / own.get("group_size", 64) if own.get("bits") else 2
    table = args.get("ngram_vocab_size_base", 0) * args.get("ple_embed_dim", 0) * each
    return int(size - table) + DRAFTER_BYTES if table < size else size


def drafter(config: dict) -> tuple[str, str] | None:
    args = config.get("text_config") or config
    return DRAFTERS.get((args.get("hidden_size"), args.get("num_hidden_layers"))) if is_qwen4(config) else None


def memory_bytes(need: dict) -> int:
    """What one Mac needs for the whole model."""
    return need["layers"] * need["layer_bytes"] + need["embed_bytes"] + need["head_bytes"] + DRAFTER_BYTES


def plan(need: dict, main: dict, helper: dict | None, spread: bool = False) -> int:
    """How many of the first layers the helper takes; 0 means the main Mac runs it alone.

    `main` and `helper` are {free, budget, speed}. One Mac is as fast as two when the model fits
    (measured: 43 and 41 tokens/s), so the second one only joins when it has to, or when asked."""
    n, each, alone = need["layers"], need["layer_bytes"], memory_bytes(need) + ROOM
    if helper is None or (alone <= main["free"] and not spread):
        if alone > main["budget"]:
            raise RuntimeError(f"Too big: it needs {alone / 1e9:.0f} GB and this Mac can give it {main['budget'] / 1e9:.0f} GB")
        return 0

    def fits(memory):  # layers that fit on the helper
        return max(0, int((memory - need["embed_bytes"] - ROOM) / each))
    most = min(fits(helper["budget"]), n - 1)
    least = max(FIRST_LAYERS, math.ceil((alone - main["budget"]) / each))
    if least > most:
        raise RuntimeError(f"Too big: it needs {alone / 1e9:.0f} GB and these Macs can hold "
                           f"{(main['budget'] + helper['budget']) / 1e9:.0f} GB")
    wanted, spare = math.ceil((alone - main["free"]) / each), fits(helper["free"])
    even = round(n / (1 + 1.35 * main["speed"] / helper["speed"]))  # both take as long: 10 of 40 on an M1 beside an M5
    take = max(wanted, min(even, spare)) if wanted <= spare else (wanted + spare) // 2  # short on both: share it
    return min(max(take, least), most)
