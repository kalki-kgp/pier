# One big model on two ordinary MacBooks, working at the same time

Research report for Pier. All measurements are from 25 December 2026, on one pair of Macs. The raw logs are in [`data`](data), the test scripts in [`scripts`](scripts), and the problems found on the way in [LOG.md](LOG.md).

## Summary

- **The question:** can two everyday MacBooks and a plain USB-C charging cable run a language model that fits on neither of them, with both working at the same time instead of taking turns?
- **Yes.** A 6-bit Qwen4 35B (it needs about 31 GB) runs across an M1 Air with 16 GB and an M5 Air with 32 GB at about 24 tokens per second in chats.
- **Working in parallel helps, but how much depends on the model.** Against taking turns it was 79% faster with the 4-bit model (41.3 against 23.1 tokens/s) and 13% faster with the 6-bit one (26.0 against 23.1).
- **It is not a way to speed up a model that already fits.** The 4-bit model is as fast or faster on the M5 alone (42.8).
- **The output is right.** At full precision, all 6 parallel runs on the real model gave the same 100 words as writing one word at a time.
- **It holds up.** 41 minutes of non-stop requests: 240 requests, no errors, and every answer that could be checked was correct. This run came after fixing a memory problem that an earlier run had exposed.

## Setup

| | Helper | Main Mac |
|---|---|---|
| Mac | MacBook Air M1, 16 GB, macOS 27.2.1 | MacBook Air M5, 32 GB, macOS 27.0 |
| Its part of the 6-bit model | first 10 layers, 7.6 GB | other 30 layers and the drafter, 22.5 GB |

Pier chooses how many layers go where from the free memory at that moment. The 41-minute test and the lab runs with the 6-bit model used 10 and 30. The first long test, before the fix, used 8 and 32.

- **Link:** a USB-C charging cable, which macOS turns into a direct network. About 38 MB/s and 0.4 to 0.8 ms. Wi-Fi between the same Macs took about 54 ms and lost 15% of packets.
- **Software:** MLX 0.33.0, and mlx-lm pinned to the commit of pull request 2140, which adds Qwen4. The lab tests ran in a separate copy with its own scripts; the app tests ran in Pier.
- **Models:** `AtomicChat/Qwen4-35B-A3B-Uncensored-MLX-AD-6bit`, `mlx-community/Qwen4-35B-A3B-Heretic-V2-4bit-text`, and the drafter `incoai/Qwen4-35B-A3B-DFlash2`.

## How it works

1. **The model is cut in two.** The M1 runs the first layers and sends its result over the cable. The M5 runs the rest.
2. **A small drafter guesses the next words.** The big model then checks a group of them in one pass.
3. **Both Macs work at once, like an assembly line.** While the M5 checks one group, the M1 already works on the next one. If a guess was wrong, the group behind it is thrown away.
4. **Doubtful guesses are swapped on the way.** Each new guess also covers the group in flight. Where it disagrees, that group was wrong 57 of 63 times, so it is cut there and the new guess is sent behind it.
5. **The GPUs are kept warm.** After a pause of 15 to 30 ms the M5's next pass is 25 to 34% slower. A tiny dummy calculation during the wait removes that.
6. **Wrong guesses can be undone.** Most Qwen4 layers are recurrent, so their state can't simply be shortened. Each pass records what it needs to go back to any word in the group.
7. **The n-gram table stays on the SSD.** It is about a third of the file, and only a few rows are needed per word.
8. **The two latest conversations stay ready.** The next question only reads what is new.

## Results

### What working in parallel adds (4-bit model, lab)

![Tokens per second for each step](figures/parallel-steps.svg)

| | code | maths | chat | mean |
|---|---|---|---|---|
| taking turns, groups of 4 | 24.4 | 28.2 | 16.6 | 23.1 |
| both at once, groups of 2 | 38.0 | 38.7 | 24.8 | 33.8 |
| + swap doubtful guesses | 41.0 | 44.1 | 28.4 | 37.8 |
| + keep both GPUs warm | 44.8 | 46.4 | 32.6 | 41.3 |
| the M5 alone, groups of 4 | 47.8 | 48.1 | 32.5 | 42.8 |

Always picking the likeliest word, 120 tokens per prompt (160 for the M5 alone), 8 layers on the M1.

### The model that needs both Macs (6-bit, lab)

| | code | maths | chat | mean |
|---|---|---|---|---|
| taking turns, groups of 4 | 22.1 | 27.3 | 19.9 | 23.1 |
| parallel, groups of 2 | 27.9 | 28.8 | 21.1 | 26.0 |

The gain is smaller here. The M5's own part takes longer with 6-bit weights (about 41 ms a round against 33), so there is less waiting to remove.

### In the app

| | runs on | short answers | one long answer | reading a 4,000-token prompt |
|---|---|---|---|---|
| 4-bit | the M5 alone | 59 tokens/s | 39 | 540 |
| 6-bit | both | 34 to 37 | 24 | 347 |

The app is faster than the lab for short answers mainly because of one fix: layers built by hand were still in training mode, which uses a slower path for the recurrent layers. The app also picks its group size while it writes.

### 41 minutes without a pause (6-bit, both Macs)

![Chat speed before and after the memory fix](figures/chat-speed.svg)

| Request | Count | Result | First word, median |
|---|---|---|---|
| Chat with follow-up questions | 124 | all answered | 1.4 s |
| Sum of two numbers | 24 | all correct | 0.5 s |
| Think first, then multiply | 17 | all correct | 0.5 s |
| Find a number in a text of up to about 12,000 words | 27 | all found | 29.5 s |
| Two questions at the same moment | 24 | all correct | not measured |
| Stop in the middle of an answer | 24 | the next request always worked | not measured |

- Chat speed was 23.6 tokens/s on average (16 to 50). By thirds of the run it was 24.4, 24.0 and 22.5, so there may be a small decline.
- The M1's part held between 7.85 and 7.98 GB, and the M5's between 23.0 and 23.4 GB.
- The test was planned for 60 minutes and was stopped at 41 to save time.

### The memory problem

The first run of that test had no wrong answers either, but it got slower every few minutes. MLX keeps the memory of finished work for reuse and sets no limit of its own. Requests of different sizes rarely reuse it, so it piled up until the M1 ran out of room.

| The same one-minute test | before | after |
|---|---|---|
| The M1's part, start to end | 7.94 to 12.30 GB in 7 requests | 7.71 to 7.88 GB in 8 requests |
| The M5's part, start to end | 23.12 to 25.73 GB | 22.84 to 23.16 GB |
| Writing speed right after | 14.0 tokens/s | 24.5 tokens/s |

To check the cause, the same 500-token story was timed in the slow state (9.7 tokens/s) and after only reloading the model (19.9). The first run also had a large download going for its first minutes, so its curve in the figure is not a clean comparison. The table above is.

### Ordinary models

Pier's other engines have the same memory limit now. Each got requests of many sizes, up to about 4,000 words, with a number hidden in the text that the answer had to name.

| Model | Runs on | Right | Memory at the start | Highest | At the end | Speed, first to last quarter |
|---|---|---|---|---|---|---|
| Qwen3-1.7B, 4-bit | the M1 alone | 15 of 15 | 1.30 GB | 1.56 GB | 1.30 GB | 35 to 44 tokens/s |
| Qwen3-Coder-30B-A3B, 4-bit | the M5 alone | 20 of 20 | 17.56 GB | 17.68 GB | 17.57 GB | 33 to 31 tokens/s |
| Qwen2.5-0.5B, 4-bit | both, taking turns (memory of the M1's part) | 51 of 51 | 0.37 GB | 0.39 GB | 0.35 GB | not measured |

The first two ran for two and a half minutes, the last one for one minute. They show that memory stays flat after the fix. How fast it grew before the fix was only measured for the Qwen4 engine.

### Is the output right?

- **Parallel against plain writing**, real model at full precision: 6 of 6 runs gave the same 100 words ([record](data/session-measurements.md)).
- **Group sizes 2, 4 and 8** on the M5 at full precision: the same 80 words for all three prompts ([log](data/lab/group-sizes-full-precision.log)).
- **In normal 16-bit use the text can differ** between group sizes, because rounding differs. In one test 61, 90 and 36 of the first 90 words were the same. The answers are different wordings, not errors.
- **The two chips round differently.** In 32-bit mode the M5's Neural Accelerators multiply about 1,000 times less exactly than the M1 (0.077%). With that turned off, the Macs agreed to about 0.0002%, except for one word in 1,000 where two experts were almost tied.

### When things go wrong

| Test | Result |
|---|---|
| Kill one Mac's part in the middle of an answer | The app says the connection is lost; pressing play loads the model again in 13 s |
| Dead network link (Wi-Fi off for 40 s) | Both sides notice after about 14 s |
| Freeze the other Mac's Pier for a while | The answer waits, then finishes |
| No internet for 15 s during a download | It says it is waiting, and goes on 7 to 18 s after the internet is back |
| Quit and reopen in the middle of a 33 GB download | It goes on; finished files are kept |

### Uncensored model

It answered all 7 questions that many models refuse or avoid ([the questions](scripts/uncensored.py); the answers are not published here). That is a small sample, and uncensored is not the same as correct. It gave a wrong number of countries that recognize Taiwan, and it listed New Testament stories as part of the Hebrew Bible.

## What didn't work

- **Reading a prompt on both Macs, then writing on one:** 139 to 209 tokens/s against 199 to 213 on the M5 alone. An estimate from random weights had promised 243.
- **Groups sized by the drafter's confidence:** 34.4 to 39.8 tokens/s against 40.5 with fixed groups of 2.
- **Letting the drafter use the model's own dice when picking at random:** 38.0 against 37.8, so no clear gain.
- **Splitting a model that fits on one Mac:** it only makes it slower. A 0.5B model wrote 149 tokens/s on the M1 alone and about 80 across both.

## What is new here, and what is not

- **Not new:** splitting a model across computers, guessing ahead, and overlapping the two. PipeInfer described that combination in 2024 ([arXiv 2407.11798](https://arxiv.org/abs/2407.11798)).
- **What this work adds:** a working version for two ordinary MacBooks on a charging cable, for a model with mostly recurrent layers, with in-flight swapping and warm GPUs, inside an app.
- **Other apps, as of 25 December 2026:** exo and oMLX can also split models across Macs. In what we read, oMLX turned drafters off when it splits, and an open exo pull request did the same for this kind of split. We did not run them side by side, so this report makes no speed claim against them.

## Limits

- One pair of Macs, one day, and mostly one run per number. Differences of a few percent mean little.
- Lab and app numbers used different lengths and settings, so compare within a table, not between tables.
- The checked questions were easy. The quality of the answers was not measured with a benchmark.
- The 4-bit and 6-bit models are different uncensored versions, so their quality can't be compared from this.
- Neither Air has a fan. In the lab the M5 slowed by about 20% after 70 s of non-stop writing, most likely from heat, but temperature was not measured.
- Pulling the cable during an answer was not tested, only a dead link and killed or frozen processes.
- At most two Macs, and at most 32,768 tokens per conversation, for Qwen4.

## Repeat it

1. Install the same version of Pier on both Macs, connect them with a USB-C cable, and pair them.
2. Get the 6-bit model on the Mac with more memory and press play.
3. Run a script from [`scripts`](scripts) on a Mac that shows the model as running:
   - `story500.py`: speed of one 500-token answer
   - `grow.py`: memory over a minute of requests of many sizes
   - `soak.py 1`: an hour of mixed, checked requests
   - `uncensored.py`: the 7 questions
   - `ordinary.py`: the same kind of check for ordinary models

The scripts are the ones used here, with local paths replaced by `SCRATCH`, so set that folder first. The ones that measure memory also call `m5.sh`, a small wrapper that runs a command on the other Mac over SSH; you need your own.

The automatic tests need no second Mac: `cd engine && .venv/bin/python -m unittest discover tests`
