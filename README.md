# Pier

Turns a Mac into a private, OpenAI-compatible LLM server running MLX models on Apple silicon, and shows every Mac running Pier on the network as a topology.

Download and a short demo: [pier.paperknife.app](https://pier.paperknife.app)

- `engine/` – `pierd`, a Python daemon (MLX + mlx-lm, pinned to the commit that adds Qwen4). The HTTP API is on :52500.
  - `/v1/chat/completions` and `/v1/models` – OpenAI-compatible, streaming, open to the network
  - `/pier/*` – control API for the app (status, models, download, load). State-changing calls only work from this Mac.
  - Bonjour `_pier._tcp` discovery through macOS's own `dns_sd`. Every path to a peer is tried on its own interface, and the best working one is used: Thunderbolt, USB-C cable, Ethernet, then Wi-Fi
  - Websites can't use the control API, and only pages on the local network can use `/v1`
- `app/` – SwiftUI app. It starts `pierd` if nothing is listening and stops it on quit.

## Install
Download `Pier-<version>.dmg` from [Releases](https://github.com/kalki-kgp/pier/releases) and drag Pier to Applications. It needs an Apple silicon Mac on macOS 26 and brings its own Python and MLX, so nothing else is needed.

Pier isn't notarized, so macOS refuses the first launch. Open it once, then press **Open Anyway** in System Settings > Privacy & Security. Or clear the download flag in Terminal:
```sh
xattr -dr com.apple.quarantine /Applications/Pier.app
```
**Getting started** on the right side of the window leads through the first model, the first chat and a second Mac.

Pier asks pier.paperknife.app once a day whether a newer version is out and shows **Update** in its window. One click downloads it, checks it and restarts. Macs that share a model need the same version.

That daily question also counts how many Macs use Pier. It carries Pier's version, the macOS version, the chip, the day Pier was installed and the number of paired Macs. The site adds the country and keeps only totals per day: no ID, no IP address, and nothing about your models or chats. **Pier > Check Every Day** turns it off.

## Build from source
```sh
cd engine && uv venv --python 3.13 && uv pip install -r pyproject.toml
cd ../app && ./build.sh && open Pier.app
```
The website is in `site/`: `python3 build.py` writes the recorded answer into the page, `wrangler deploy` publishes it.

`app/release.sh` builds the self-contained app (bundled Python + engine) and `dist/Pier-<version>.dmg`.
Logs: `~/Library/Logs/Pier/pierd.log`.

Fake second node on the same Mac, for working on the canvas:
```sh
cd engine && PIER_PORT=52501 PIER_NAME="Mac mini (test)" PIER_NODE_ID=fake0000test .venv/bin/python -m pierd
```

Stop only the test node: `lsof -ti tcp:52501 -sTCP:LISTEN | xargs kill`

## Models
**Get models…** in the model menu searches every MLX model on Hugging Face that can chat; you can also paste a model's link.
- Each result says where it would run: on this Mac, on another one, or on your Macs together. For Qwen4 that counts the memory it needs, not the size of its file.
- With paired Macs you choose which one downloads it. The best one comes first, with its free space.
- Without internet a download waits, and it goes on after Pier restarts. At most one file (about 5 GB) starts over.
- Cancelling or deleting frees the space, except for files another model also uses.
- Models that ask you to accept terms on huggingface.co can't be downloaded yet, because Pier has no sign-in.

## Chat
The bubble button or ⌘N opens a chat with the running model, wherever it runs. Return sends, Shift+Return makes a new line. **Think** lets models that can do so reason first; the reasoning folds away above the answer. Chats are saved only on this Mac, in `~/Library/Application Support/Pier/chats`.

## More than one Mac
1. Open Pier on every Mac. A cable between two of them is best. A plain USB-C charging cable works (macOS makes a direct network over it, about 1 ms away); Wi-Fi works too, but is much less steady.
2. Click **Pair** on the link between two Macs and check that both show the same 6-digit code. With three or more, pair each one with the Mac you start from, and put them all on the same network: they also talk to each other. To start from any of them, pair them all with each other.
3. Choose a model and press play. The list has the models of all your Macs, and Pier decides where to run it: on one Mac if it fits there, across several if it doesn't. A model that fits your fastest Mac is faster there alone.

You can start, stop and use a model from any paired Mac, and `/v1` reaches it from there.

More than two Macs share an ordinary model by taking turns, which adds room, not speed. Tested so far with three and four simulated Macs on one machine, and with two real ones. Qwen4 uses two at most: of the paired Macs with enough room, the best connected one.

### Qwen4
Qwen4 has its own engine (`pierd/qwen4`), on one Mac or two:
- A small drafter (DFlash 2) guesses the next words and the model checks several at once. How many adapts to how good the guesses are.
- Its n-gram table, about a third of the file, stays on the SSD.
- Across two Macs they work in parallel: the helper runs the first layers on the next group of words while the main Mac checks the current one.
- The Mac that has the model sends the helper its layers once, over the cable. They stay in `~/Library/Caches/Pier`; the model list shows their size and can delete them.
- The next question in a conversation only reads what is new.

Measured with a MacBook Air M5 (32 GB) and a MacBook Air M1 (16 GB) on a USB-C charging cable, in tokens per second:

| Qwen4-35B-A3B | runs on | short answers (120 tokens) | one long answer (1,300 tokens) |
|---|---|---|---|
| 4-bit, needs 21 GB | the M5 alone | 59 | 39 |
| 6-bit, needs 31 GB | both | 35 | 24 |

Limits: a conversation can be 32,768 tokens long, and two Macs at most.

How it was built and measured, with the raw logs: [research](research/README.md).

### Other models
These take turns on every token, so splitting makes room and not speed.
- This Mac becomes rank 0 and runs the last layers. Paired Macs run `pierd.shard` as the later ranks, on the earlier layers.
- Layers go to the fastest Mac first, as many as its free memory allows, and the others take the rest (`cluster.plan_split`).
- Ranks talk over mx.distributed's ring backend, which only listens on 127.0.0.1. `link.py` carries it between Macs over TLS keyed by the pairing (pierd's port + 40), on the path discovery picked.
- Rank 0 runs mlx-lm's server on 127.0.0.1:52510; pierd proxies `/v1` to it and only ever serves the model the split was started with. Members answer `/v1` with 409.
- If a Mac drops out, the split stops and says why.
- Only architectures whose mlx-lm module uses `PipelineMixin` can split. Detected live (`models.splittable`): Qwen2/2.5, Qwen3-MoE/3.5/Next, DeepSeek, GLM-4-MoE, Ministral/Mistral 4. Plain Qwen3, Llama and Gemma can't.
- Not yet: RDMA/jaccl for TB5 Macs.

Running `pierd` by hand over SSH: macOS blocks background programs from the local network until they're allowed, so keep it attached to the session.

Tests: `cd engine && .venv/bin/python -m unittest discover tests` and `app/test.sh`
