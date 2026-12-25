# Qwen4-35B-A3B (4-bit, uncensored) on the M5 Air 32 GB and M1 Air 16 GB, 25 Dec 2026
USB 2 cable (~38 MB/s, 0.6 ms). Real model, 3 prompts x 160 tokens, greedy, n-gram table on SSD.

## Writing, tokens/s (average of code, maths, chat)
| DFlash 2 block | M5 alone | M1 10 layers + M5 30 |
|---|---|---|
| off | 34.6 | 20.3 |
| 3 | 41.9 | 21.7 |
| 4 | 42.8 | 21.3 |
| 6 | 36.8 | 21.0 |
| 8 | 39.7 | 22.7 |

Chat gains least from guessing (block 4 to 8 is slower than off), code and maths gain about 40%.

## Reading a prompt, tokens/s ("read together, write alone")
| | alone | together |
|---|---|---|
| 1000 tokens, 10 layers on the M1, pieces of 512 | 209-213 | 139 |
| 3000 tokens, same | 199-200 | 169 |
| 3000 tokens, 8 layers, pieces of 128 / 256 | 212 | 207 / 209 |

No gain on this pair. The estimate from random weights (243 against 188) was wrong.

## Is the split correct? Yes
- On the M5 alone, blocks against one at a time in full precision: identical. Text drift with guessing is 16-bit rounding.
- The M5's Neural Accelerators do 32-bit matmul about 1000x less exactly than the M1 (0.077%); MLX_ENABLE_TF32=0 turns that off.
- With that off, the Macs agree to ~0.0002% except one word in 1000: layer 3, word 698, where the 8th and 9th expert are 0.0000014 apart
  (typical gap 0.017). Forcing that tie on the M5 alone gives the M1's word and scores (nudge_check.py).
- First 3 rows of the indexer's block keys differ between the Macs, but the model never reads them.
- Bug found and fixed: prompts over a few thousand tokens blocked both sides (each waiting to send). Covered by test_duo.

## Both Macs at the same time: the assembly line (`run_line` in duo.py)
While the M5 checks one group of guessed words, the M1 already works on the next group. 4-bit, 120 tokens, tokens/s:

| | code | maths | chat | average |
|---|---|---|---|---|
| taking turns, block 4 (8 layers on the M1) | 24.4 | 28.2 | 16.6 | 23.1 |
| line, groups of 2 | 38.0 | 38.7 | 24.8 | 33.8 |
| + swap doubtful guesses in flight | 41.0 | 44.1 | 28.4 | 37.8 |
| + keep both GPUs warm (8 layers) | 44.8 | 46.4 | 32.6 | 41.3 |
| same with 10 layers on the M1 (two runs) | 43.1-44.2 | 44.8-46.2 | 33.6-34.1 | 40.5-41.5 |
| M5 alone, block 4 (160 tokens) | 47.8 | 48.1 | 32.5 | 42.8 |

- Swapping: each new proposal also covers the group in flight. Where it disagrees, that group was wrong 57 of 63 times, so the group is
  cut at the first changed word and the new guesses are sent behind it.
- Warm GPUs: after a gap of 15-30 ms the M5's next pass is 25-34% slower. Tiny dummy work during the wait removes that (idle_cost.py).
  On the M1 the effect is under 10%.
- Exact: at full precision on the real model, 6 of 6 runs gave the same 100 words as plain writing (exact_line.py).
- Tried, no gain: group size from the drafter's confidence (34.4-39.8 against 40.5), groups of 3 or 4, groups of 1.
- With temperature 0.7, top_p 0.95 (10 layers on the M1): 37.8 tokens/s on average. Letting the guesser use the model's own dice for each
  word: 38.0, so no clear gain (chat 28.9 to 31.3, code 42.5 to 40.8). The words never depend on the guesses (test_duo).

## 6-bit: AtomicChat/Qwen4-35B-A3B-Uncensored-MLX-AD-6bit, needs both Macs
M1 10 layers (7.6 GB), M5 30 layers (22.5 GB with the drafter), table on the M5's SSD. 120 tokens, greedy, tokens/s, M5 rested first:

| | code | maths | chat | average |
|---|---|---|---|---|
| taking turns, block 4 | 22.1 | 27.3 | 19.9 | 23.1 |
| assembly line, groups of 2 with swaps | 27.9 | 28.8 | 21.1 | 26.0 |

- Long prose answer: 24.2. Terminal chat at temperature 0.7: 21-27.
- The table read was 7-13 ms a round (slow Python, not the SSD). Direct parallel reads: 2.5-3 ms, 21.3 to 24.2 on the long answer.
- After about 70 s of nonstop writing the M5 slows by about 20%, most likely heat (no fan). Measured only from our own timings.
- Groups of 3: one run each, better on maths (36 against 29) and worse on prose (20 against 24). Not settled.
- Not tried: 12-13 layers on the M1, which would balance the two better but leaves the M1 little free memory.
- This compares two different uncensored edits (4-bit Heretic V2, 6-bit AtomicChat), and answer quality has not been measured.
