# Engineering log, 25 December 2026

What was found, why it happened, what changed, and how it was checked. Times are local (UTC+5:30). Commits are on the branch `qwen4-in-pier`; "lab" means the separate research branch.

## Timeline

| Time | Work | Commit |
|---|---|---|
| 00:42 | First working split between two real Macs, with pairing and an encrypted link | `b23e0d1` |
| 00:48 | Layers shared by the memory each Mac really has | `961dc21`, `1786113` |
| 03:26 | Lab: Qwen4 split in two with the DFlash 2 drafter, table on the SSD | lab |
| 03:59 to 04:03 | Lab: proof that the split is correct | lab |
| 04:12 to 04:23 | Lab: both Macs at once, swaps, warm GPUs | lab |
| 04:57 | Lab: the 6-bit model on both Macs | lab |
| 06:18 to 06:45 | The Qwen4 engine in Pier, on one Mac or two | `c9c1236`, `56bc879`, `2437daa` |
| 14:51 to 15:18 | Getting models inside Pier, chat window | `092a3d0`, `a195f9c` |
| 15:50 to 16:11 | Updates, first steps, downloads that survive interruptions | `a8647bd`, `29f0484`, `3737e47`, `1b4a60d` |
| 16:11 to 16:22 | First long chat test: slows down, memory grows | |
| 16:30 | Memory fix | `0e079f1` |
| 16:36 | A paired Mac that has just started gets a moment to show up | `a340c22` |
| 16:39 to 17:20 | Second long chat test, 41 minutes, clean | |

## Problems found and fixed

### Connecting two Macs
- **The Macs never found each other.** The Python discovery library didn't see the other Mac. Pier now uses macOS's own discovery.
- **Traffic for the cable went over Wi-Fi.** macOS sends self-assigned addresses over Wi-Fi unless told otherwise. Every connection is now tied to the interface it was tested on.
- **A long prompt could hang both Macs.** Each side waited to send before it read. Sending now has its own thread, and a test covers it.
- **Any request could swap the split model for another one.** The model server allowed it. Pier now fixes the model that was started.

### Speed
- **Waiting made the M5 slower.** Pauses of 15 to 30 ms made its next pass 25 to 34% slower. Tiny work during the wait removed that ([M5](data/lab/idle-cost-m5.log), [M1](data/lab/idle-cost-m1.log)).
- **Reading the n-gram table took 7 to 13 ms a round.** The cause was slow Python code, not the SSD. Direct parallel reads take 2.5 to 3 ms, and a long answer went from 21.3 to 24.2 tokens/s.
- **Layers built by hand stayed in training mode.** That path is slower for the recurrent layers: about 3 times when reading and 1.3 times when writing.

### Memory
- **The M1's real limit is 11 GB for a model.** At 12 GB its memory speed fell from about 60 to 4 GB/s ([log](data/app/m1-real-memory-limit.log)). Pier used to show far less room than there was.
- **Memory grew with every answer.** MLX has no limit on the memory it keeps for reuse, and the state of a finished answer stayed until the next question. Pier now caps the first at 512 MB in all its engines and drops the second at once. A new test fails on the old code and passes on the new.

### Models and downloads
- **Deleting a model freed no space.** The Hugging Face library keeps big files in a shared store. Pier now deletes through that library.
- **The time left was badly wrong.** It showed almost 6 hours for a download that took under half an hour ([before](data/app/download-32gb-before.log), [after](data/app/download-32gb-after.log)). It now counts bytes as they arrive.
- **A restart lost half-finished files.** Eight big files were downloading at the same time, and none could be continued. They now come one after another, so at most one starts over.
- **A download could hang after the internet came back** ([log](data/app/internet-cut-1-stuck.log)). It now says that it is waiting, and starts the file over if nothing arrives for 5 minutes.

### In the app
- **Pressing play right after opening Pier said "Too big".** The other Mac hadn't shown up yet. Pier now waits up to 10 seconds, then names the Mac that isn't answering.
- **The chosen model was forgotten** when its Mac was slow to answer. The choice is now kept.
- **Different versions on the two Macs** could fail in confusing ways. The Macs now exchange a version number and refuse with a clear message.

## Mistakes made during this work

- **A new file replaced an existing one with the same name** (`fetch.py`), which broke splitting in the test build for a short time. The tests caught it. The release script now loads every engine module before it packs the app.
- **A 33 GB download was restarted from zero** by installing an update in the middle of it, which cost about 17 GB of extra internet traffic. That led to the restart fix above.
- **The first freeze test was invalid** because of a shell error. It was repeated, and both runs are in the record.
- **An early speed estimate was wrong.** It used random weights and promised a gain for reading prompts on both Macs. The real model showed none.

## Tests

- **Automatic:** 45 tests for the engine, and a separate set for the app (text formatting, a full chat against a pretend engine, and updates with a damaged, a wrong and a correct download). All pass.
- **With the real apps on both Macs:** installing, pairing, chat, search, download, cancel, delete, updating through the button, and running models in every mode.

## Where the evidence is

| | |
|---|---|
| [data/session-measurements.md](data/session-measurements.md) | Outputs as they were printed, with time and purpose |
| [data/app](data/app) | Long tests, downloads, interruptions, answers |
| [data/lab](data/lab) | Speed and correctness experiments, and the lab's own summary |
| [scripts](scripts) | The test programs |

Names, network addresses and local paths were removed from the logs. The numbers were not changed.
