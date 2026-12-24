# Pier

Turns a Mac into a private, OpenAI-compatible LLM server running MLX models on Apple silicon, and shows every Mac running Pier on the network as a topology.

- `engine/` – `pierd`, a Python daemon (MLX + mlx-lm). The HTTP API is on :52500.
  - `/v1/chat/completions` and `/v1/models` – OpenAI-compatible, streaming, open to the network
  - `/pier/*` – control API for the app (status, models, download, load). State-changing calls only work from this Mac.
  - Bonjour `_pier._tcp` discovery through macOS's own `dns_sd`. Every path to a peer is tried on its own interface, and the best working one is used: Thunderbolt, USB-C cable, Ethernet, then Wi-Fi
  - Websites can't use the control API, and only pages on the local network can use `/v1`
- `app/` – SwiftUI app. It starts `pierd` if nothing is listening and stops it on quit.

## Install
Download `Pier-<version>.dmg` from [Releases](https://github.com/kalki-kgp/pier/releases) and drag Pier to Applications. It needs an Apple silicon Mac on macOS 26 and brings its own Python and MLX, so nothing else is needed.

Pier isn't notarized, so clear the download flag once before the first launch:
```sh
xattr -dr com.apple.quarantine /Applications/Pier.app
open /Applications/Pier.app
```

## Build from source
```sh
cd engine && uv venv --python 3.13 && uv pip install -r pyproject.toml
cd ../app && ./build.sh && open Pier.app
```
`app/release.sh` builds the self-contained app (bundled Python + engine) and `dist/Pier-<version>.dmg`.
Logs: `~/Library/Logs/Pier/pierd.log`.

Fake second node on the same Mac, for working on the canvas:
```sh
cd engine && PIER_PORT=52501 PIER_NAME="Mac mini (test)" PIER_NODE_ID=fake0000test .venv/bin/python -m pierd
```

Stop only the test node: `lsof -ti tcp:52501 -sTCP:LISTEN | xargs kill`

## Split mode (one model across Macs)
Use it for a model that's too big for one Mac. The Macs take turns on every token, so a model that already fits on your fastest Mac runs faster there alone.

1. Open Pier on both Macs. A cable between them is best. A plain USB-C charging cable works (macOS makes a direct network over it, about 1 ms away); Wi-Fi works too, but is much less steady.
2. Click **Pair** on the link between the Macs and check that both show the same 6-digit code.
3. Choose a model and click **Split across 2 Macs**. Each Mac downloads only the files it needs.

How it works:
- This Mac becomes rank 0 and runs the last layers. Paired Macs run `pierd.shard` as the later ranks, on the earlier layers.
- Layers go to the fastest Mac first, as many as its free memory allows, and the others take the rest (`cluster.plan_split`).
- Ranks talk over mx.distributed's ring backend, which only listens on 127.0.0.1. `link.py` carries it between Macs over TLS keyed by the pairing (pierd's port + 40), on the path discovery picked.
- Rank 0 runs mlx-lm's server on 127.0.0.1:52510; pierd proxies `/v1` to it and only ever serves the model the split was started with. Members answer `/v1` with 409.
- If a Mac drops out, the split stops and says why.
- Only architectures whose mlx-lm module uses `PipelineMixin` can split. Detected live (`models.splittable`): Qwen2/2.5, Qwen3-MoE/3.5/Next, DeepSeek, GLM-4-MoE, Ministral/Mistral 4. Plain Qwen3, Llama and Gemma can't.
- Not yet: RDMA/jaccl for TB5 Macs.

Running `pierd` by hand over SSH: macOS blocks background programs from the local network until they're allowed, so keep it attached to the session.

Tests: `cd engine && .venv/bin/python -m unittest discover tests`
