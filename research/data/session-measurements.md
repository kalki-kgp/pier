# Measurements as they were printed

Copied by script from the record of the working session: the time (UTC, 25 Dec 2026 in India), what was run, and its output. Names, addresses and paths are replaced; long outputs keep their last 3,500 characters. Early entries include mistakes that were fixed later.

## 2026-12-24 19:07 UTC · Compare the split model's speed and output with the M1 alone

```text
loading None [8, 16] None [('loading', None)]
loading None [8, 16] None [('loading', None)]
ready [16, 23] [8, 16] None [('loading', None)]
ready [16, 23] [8, 16] None [('loading', None)]
ready [16, 23] [8, 16] None [('ready', [0, 15])]
0.5B split               first token  57.95s  prompt 24 tok (0/s)  generation   60.2 tok/s over 15 | '\n\nExplain in detail how a pier is built, step by step.'
0.5B split b             first token   0.15s  prompt 24 tok (156/s)  generation   60.5 tok/s over 15 | '\n\nExplain in detail how a pier is built, step by step.'
0.5B split long          first token   1.69s  prompt 1941 tok (1151/s)  generation   71.5 tok/s over 49 | '\n\nThe harbour log lists ships, cargo and tides for each day. The harbour log lists ships, '
--- same model, M1 alone
{"ok": true}0.5B M1 alone            first token   0.75s  prompt 43 tok (57/s)  generation  149.0 tok/s over 100 | 'Building a pier involves a series of intricate steps that require careful planning and exe'
0.5B M1 alone long       first token   0.98s  prompt 1960 tok (2000/s)  generation  129.2 tok/s over 50 | 'Building a pier involves several key steps and considerations to ensure a safe and efficie'
SCRATCH/out-0.5B_split.txt SCRATCH/out-0.5B_M1_alone.txt differ: char 1, line 1
SCRATCH/out-0.5B_split_long.txt SCRATCH/out-0.5B_M1_alone_long.txt differ: char 1, line 1
127.0.0.1 - - [25/Dec/2026 00:38:32] "POST /v1/chat/completions HTTP/1.1" 200 -
2026-12-25 00:38:33,754 - INFO - Prompt processing progress: 1939/1941
2026-12-25 00:38:33,767 - INFO - Prompt processing progress: 1940/1941
2026-12-25 00:38:33,776 - INFO - Prompt processing progress: 1941/1941
```

## 2026-12-24 19:09 UTC · Lock the split to its chosen model, add stats, and measure again

```text
F841 Local variable `started` is assigned to but never used
   --> pierd/server.py:304:13
    |
302 |             body["model"] = cluster.shard.repo
303 |             conn = http.client.HTTPConnection("127.0.0.1", RANK0_HTTP_PORT, timeout=600)
304 |             started, sent = time.time(), False
    |             ^^^^^^^
305 |             stats = cluster.stats
306 |             stats["active"] += 1
    |
help: Remove assignment to unused variable `started`
    |
303 |             conn = http.client.HTTPConnection("127.0.0.1", RANK0_HTTP_PORT, timeout=600)
    -             started, sent = time.time(), False
304 +             _started, sent = time.time(), False
305 |             stats = cluster.stats
    |
note: This is an unsafe fix and may change runtime behavior

Found 1 error.
1 unsafe fix available with `--fix --unsafe-fixes`.
5/15 M1 sees [("the M5", 'laptop', 'usb', '<ip>', 0.8, True)] | M5 sees [('the M1', 'laptop', 'usb', '<ip>', 0.7, True)]
5 4s M1 ready [16, 23] None | M5 [('ready', [0, 15])]
{"object": "list", "data": [{"id": "mlx-community/Qwen2.5-0.5B-Instruct-4bit", "object": "model", "created": 1798139366, "owned_by": "pier"}]}
0.5B split               first token   0.70s  prompt 43 tok (61/s)  generation   79.5 tok/s over 100 | 'Building a pier involves a series of intricate steps that require careful planning and exe'
0.5B split long          first token   0.61s  prompt 1960 tok (3190/s)  generation   72.6 tok/s over 50 | 'Building a pier involves several key steps and considerations to ensure a safe and efficie'
IDENTICAL output
IDENTICAL output_long
{'state': 'ready', 'error': None, 'repo': 'mlx-community/Qwen2.5-0.5B-Instruct-4bit', 'loaded_at': 1798139366.981476, 'weights_bytes': 0, 'active': 0, 'queued': 0, 'served': 2, 'tokens_out': 152, 'last_tps': 74.10666770321318, 'last_prompt_tps': None, 'peak_bytes': 0, 'metal_active_bytes': 0}
```

## 2026-12-24 19:37 UTC · Fix Pier's free-memory figure, test it, and restart both Macs' nodes

```text
All checks passed!
Ran 13 tests in 0.078s
OK
4/15 M1 sees [("the M5", 'laptop', 'usb', '<ip>', 0.3, True)] | M5 sees [('the M1', 'laptop', 'usb', '<ip>', 0.7, True)]
the M1 free for a model 11.1 of max 12.7 GB
the M5 free for a model 16.2 of max 26.8 GB
4-bit M5 now     M1  3.6 GB, M5 13.6 GB | with 15% room: M1  4.1/11, M5 15.6/15.9
4-bit M5 cleared M1  0.4 GB, M5 16.8 GB | with 15% room: M1  0.4/11, M5 19.3/24
6-bit M5 now     M1  9.8 GB, M5 15.0 GB | with 15% room: M1 11.3/11, M5 17.2/15.9
6-bit M5 cleared M1  4.1 GB, M5 20.7 GB | with 15% room: M1  4.8/11, M5 23.8/24
8-bit M5 now     M1 10.8 GB, M5 21.6 GB | with 15% room: M1 12.4/11, M5 24.8/15.9
8-bit M5 cleared M1 10.8 GB, M5 21.6 GB | with 15% room: M1 12.4/11, M5 24.8/24
```

## 2026-12-24 21:45 UTC · Simulate which two-Mac technique could be faster

```text
tok/s estimates (first-order model, only for ranking ideas)

4-bit M5 alone                     plain 33 | DFlash2 low/high accept 42 / 63 | + work-ahead - -
4-bit split 14/26                  plain 24 | DFlash2 low/high accept 30 / 46 | + work-ahead 31 50
6-bit M5 alone (does NOT fit)      plain 23 | DFlash2 low/high accept 30 / 44 | + work-ahead - -
6-bit split 14/26                  plain 16 | DFlash2 low/high accept 21 / 32 | + work-ahead 21 35
accept 0.65: tokens per round 2.8, block fully right 5% of rounds
accept 0.8: tokens per round 4.2, block fully right 21% of rounds
```

## 2026-12-24 21:46 UTC · Set up the research copy and time real Qwen4 layers on the M1

```text
mlx 0.33.0 mlx-lm 0.1.dev1+gc5e2f287b
1/4 built linear_attention, 0.5 GB, 1s
2/4 built linear_attention, 1.0 GB, 2s
3/4 built linear_attention, 1.5 GB, 3s
4/4 built full_attention, 1.9 GB, 4s
4-bit,  1 tokens: 1.65 ms per layer, 66 ms for all 40, 1.65 ms per token-layer
4-bit,  2 tokens: 2.75 ms per layer, 110 ms for all 40, 1.37 ms per token-layer
4-bit,  4 tokens: 4.91 ms per layer, 197 ms for all 40, 1.23 ms per token-layer
4-bit,  8 tokens: 7.47 ms per layer, 299 ms for all 40, 0.93 ms per token-layer
4-bit, 16 tokens: 12.65 ms per layer, 506 ms for all 40, 0.79 ms per token-layer
prompt reading: 53 tokens/s for all 40 layers
```

## 2026-12-24 21:49 UTC · Compare two number formats for Qwen4 layers on the M1

```text
4-bit float16,  1 tokens: 1.53 ms per layer, 61 ms for all 40, 1.53 ms per token-layer
4-bit float16,  8 tokens: 6.19 ms per layer, 247 ms for all 40, 0.77 ms per token-layer
float16 prompt reading: 64 tokens/s for all 40 layers
4-bit bfloat16,  1 tokens: 1.68 ms per layer, 67 ms for all 40, 1.68 ms per token-layer
4-bit bfloat16,  8 tokens: 6.37 ms per layer, 255 ms for all 40, 0.80 ms per token-layer
bfloat16 prompt reading: 59 tokens/s for all 40 layers
4-bit float16,  1 tokens: 1.65 ms per layer, 66 ms for all 40, 1.65 ms per token-layer
4-bit float16,  8 tokens: 6.04 ms per layer, 241 ms for all 40, 0.75 ms per token-layer
float16 prompt reading: 67 tokens/s for all 40 layers
4-bit bfloat16,  1 tokens: 1.66 ms per layer, 66 ms for all 40, 1.66 ms per token-layer
4-bit bfloat16,  8 tokens: 6.31 ms per layer, 252 ms for all 40, 0.79 ms per token-layer
bfloat16 prompt reading: 60 tokens/s for all 40 layers
 lowpowermode         0
```

## 2026-12-24 21:56 UTC · Set up the lab on the M5 and time real Qwen4 layers there

```text
e62a322 Lab: Qwen4 split across two Macs with DFlash 2 and the n-gram table on SSD
Command did not complete within its 200s timeout and was moved to the background (ID: b4wu01up4). Output is being written to: /private/tmp/claude-501/-Users-user/3c4d55fc-26c4-455b-8acd-d22c2a9346d2/tasks/b4wu01up4.output. You will be notified when it completes. It is running now: do not start a second copy while it runs. To check interim output, use Read on that file path.
Session cwd remains ~/Developer/pier-lab/lab; directory changes made by the backgrounded command do not apply to subsequent commands.
```

## 2026-12-24 22:04 UTC · Log runner-up guesses, rerun tests, and model speeds from real timings

```text
All checks passed!
Ran 4 tests in 4.919s
OK
helper 16-bit: 7 guesses per block, 30.8 ms, layers read (20, 24, 28, 32, 36), 1.38 GB
helper 4-bit: 7 guesses per block, 22.1 ms, layers read (20, 24, 28, 32, 36), 1.00 GB
words/s, by how often each guess is right
 0.70: 1 at once: M5 alone 32, split 10/30 24, split 4/36 27 | 4 at once: M5 alone 35, split 10/30 23, split 4/36 28 | 8 at once: M5 alone 29, split 10/30 19, split 4/36 23
 0.80: 1 at once: M5 alone 32, split 10/30 24, split 4/36 27 | 4 at once: M5 alone 40, split 10/30 27, split 4/36 33 | 8 at once: M5 alone 39, split 10/30 25, split 4/36 31
 0.88: 1 at once: M5 alone 32, split 10/30 24, split 4/36 27 | 4 at once: M5 alone 46, split 10/30 30, split 4/36 37 | 8 at once: M5 alone 50, split 10/30 32, split 4/36 40

reading a prompt, both Macs working at the same time on different parts (tokens/s)
  M1  0 layers: 188
  M1  4 layers: 209
  M1  8 layers: 235
  M1  9 layers: 243
  M1 10 layers: 236
  M1 12 layers: 197
  M1 16 layers: 148
slice: 8/200 120 27.3/31.3 GB | 20.0 min | 23 MB/s | ETA 3 min
helper on M5: [exited with code 0]
```

## 2026-12-24 22:12 UTC · Write the drift check and read the two-Mac results

```text
All checks passed!
[   65s] chat  block 4:  32.5 tok/s | 2.27 words a round | ms: draft 6, other Mac 0, waiting for it 8, here 56 | same as plain for 3/160 | a prepared miss would have hit 23/57
[   72s] chat  block 6:  23.3 tok/s | 2.09 words a round | ms: draft 7, other Mac 0, waiting for it 9, here 74 | same as plain for 58/160 | a prepared miss would have hit 19/73
[   78s] chat  block 8:  27.6 tok/s | 2.65 words a round | ms: draft 8, other Mac 0, waiting for it 10, here 78 | same as plain for 18/160 | a prepared miss would have hit 11/59
[   78s] block 1: average 34.6 tok/s
[   78s] block 3: average 41.9 tok/s
[   78s] block 4: average 42.8 tok/s
[   78s] block 6: average 36.8 tok/s
[   78s] block 8: average 39.7 tok/s
=== 03:41:46 +327s 3/5 both Macs, 10 + 30
03:43:18
```

## 2026-12-24 22:21 UTC · Compare both ways against full precision on the M5

```text
All checks passed!
same 4-bit weights, now calculated in full precision (22.4 GB)
text 1
full precision: blocks vs one at a time     : typical score change 0.000, largest 0.000, choices changed 0/80
normal, one at a time vs full precision     : typical score change 1.513, largest 3.209, choices changed 2/80
normal, in blocks vs full precision         : typical score change 1.601, largest 5.563, choices changed 3/80
text 2
full precision: blocks vs one at a time     : typical score change 0.000, largest 0.000, choices changed 0/80
normal, one at a time vs full precision     : typical score change 1.259, largest 3.289, choices changed 3/80
normal, in blocks vs full precision         : typical score change 1.274, largest 3.156, choices changed 3/80
--- deadlock fix
FAIL: test_same_tokens (test_duo.T.test_same_tokens)
    self.assertTrue(done, "stuck on a long prompt"); self.assertEqual(done[0], want); print("long prompt same")
AssertionError: [] is not true : stuck on a long prompt
Ran 1 test in 46.372s
FAILED (failures=1)
    th = threading.Thread(target=lambda: done.append(run(local, back, grams, long, 5, reader=RemoteFront("127.0.0.1", 52899))[0]), daemon=True)
== after the fix
```

## 2026-12-24 22:22 UTC · Time long prompts: M5 alone against both Macs together

```text
front ready: layers 0-9, 5.1 GB, port 52800
loaded, 19.7 GB here
1000 tokens, alone   : read in 4.79s = 209 tokens/s (handover 0.00s), answer same
1000 tokens, together: read in 7.22s = 139 tokens/s (handover 0.57s), answer DIFFERENT
1000 tokens, alone   : read in 4.70s = 213 tokens/s (handover 0.00s), answer same
1000 tokens, together: read in 7.18s = 139 tokens/s (handover 0.56s), answer DIFFERENT
3000 tokens, alone   : read in 15.08s = 199 tokens/s (handover 0.00s), answer same
3000 tokens, together: read in 17.76s = 169 tokens/s (handover 0.84s), answer DIFFERENT
3000 tokens, alone   : read in 15.00s = 200 tokens/s (handover 0.00s), answer same
```

## 2026-12-24 22:24 UTC · Try smaller pieces and fewer layers on the M1

```text
All checks passed!
front ready: layers 0-7, 4.1 GB, port 52800
loaded, 19.7 GB here
3000 tokens, alone       : read in 14.18s = 212 tokens/s (handover 0.00s), answer same
3000 tokens, together/128: read in 14.50s = 207 tokens/s (handover 0.73s), answer DIFFERENT
3000 tokens, together/256: read in 14.33s = 209 tokens/s (handover 0.70s), answer DIFFERENT
FINISHED 03:55:24
```

## 2026-12-24 22:24 UTC · Compare the answers in full precision on both Macs

```text
front ready: layers 0-7, 4.6 GB, port 52800
loaded, 22.0 GB here
1000 tokens, alone       : read in 5.87s = 170 tokens/s (handover 0.00s), answer same
1000 tokens, together/256: read in 9.05s = 111 tokens/s (handover 0.61s), answer DIFFERENT
FINISHED 03:56:01
```

## 2026-12-24 22:27 UTC · Repeat both comparisons with the M5's rounding shortcut off

```text
1
front ready: layers 0-7, 4.6 GB, port 52800
pieces of 256, words 0-256: M1 differs by 0.0001% (type float32 / float32)
pieces of 256, words 256-512: M1 differs by 0.0729% (type float32 / float32)
pieces of 256, words 512-768: M1 differs by 0.0002% (type float32 / float32)
pieces of 256, words 768-1000: M1 differs by 0.0002% (type float32 / float32)
  memory handed over: 0.000% 0.001% 0.000% 0.001% 0.000% 0.000% 0.001% 0.001% 0.000% 0.000% 0.246% 0.000% 0.001% 0.000% 0.001% 0.000% 0.001% 0.000% 0.000% 0.000% 0.118%
pieces of 512, words 0-512: M1 differs by 0.0001% (type float32 / float32)
pieces of 512, words 512-1000: M1 differs by 0.0002% (type float32 / float32)
  memory handed over: 0.000% 0.001% 0.000% 0.001% 0.000% 0.000% 0.001% 0.001% 0.000% 0.000% 0.246% 0.000% 0.001% 0.000% 0.001% 0.000% 0.001% 0.000% 0.000% 0.000% 0.118%
FINISHED 03:57:30
front ready: layers 0-7, 4.6 GB, port 52800
loaded, 22.0 GB here
1000 tokens, alone       : read in 6.61s = 151 tokens/s (handover 0.00s), answer same
1000 tokens, together/256: read in 8.40s = 119 tokens/s (handover 0.59s), answer DIFFERENT
FINISHED 03:58:06
```

## 2026-12-24 22:30 UTC · Compare the M1's effect with harmless tiny noise

```text
All checks passed!
front ready: layers 0-7, 4.6 GB, port 52800
first choices: [(' is', 0.0), (' sets', 0.163), (' defines', 0.166), (' loads', 1.011), (' imports', 1.097), (' converts', 1.45)] (points behind the first)
M5 again                : typical score change 0.0000, largest 0.000, picks ' is', top six now [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
M5 + noise 1e-6 (#1)    : typical score change 0.0019, largest 0.025, picks ' is', top six now [0.001, 0.001, 0.002, -0.003, 0.001, -0.001]
M5 + noise 1e-6 (#2)    : typical score change 0.0001, largest 0.002, picks ' is', top six now [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
M5 + noise 1e-6 (#3)    : typical score change 0.0019, largest 0.025, picks ' is', top six now [0.001, 0.001, 0.002, -0.003, 0.001, -0.001]
M1 reads the prompt     : typical score change 0.1673, largest 2.535, picks ' defines', top six now [0.554, 0.072, 0.789, 0.692, 0.489, 0.431]
FINISHED 04:01:45
Ran 4 tests in 7.947s
OK
```

## 2026-12-24 22:42 UTC · First real run of the assembly line on both Macs

```text
All checks passed!
front ready: layers 0-7, 4.1 GB, port 52800
[   4s] loaded, 8 layers there, 32 here, 16.3 GB here
[  10s] code  turns of 4:  24.4 tok/s | 3.08 words a round | ms: draft 8, M1 works 45, M5 waits 54, M5 works 64
[  14s] code  line of 2:  38.0 tok/s | 1.85 words a round | ms: draft 7, M1 works 29, M5 waits 7, M5 works 32 | line broke 18/65 | doubted groups wrong 5/6, others wrong 5/58
[  18s] code  line of 3:  31.4 tok/s | 2.35 words a round | ms: draft 8, M1 works 46, M5 waits 17, M5 works 45 | line broke 26/51 | doubted groups wrong 10/10, others wrong 10/40
[  23s] code  line of 4:  28.5 tok/s | 2.81 words a round | ms: draft 10, M1 works 61, M5 waits 26, M5 works 57 | line broke 27/43 | doubted groups wrong 6/6, others wrong 15/36
[  28s] maths turns of 4:  28.2 tok/s | 3.50 words a round | ms: draft 8, M1 works 43, M5 waits 53, M5 works 63
[  32s] maths line of 2:  38.7 tok/s | 1.88 words a round | ms: draft 7, M1 works 29, M5 waits 7, M5 works 32 | line broke 18/64 | doubted groups wrong 4/6, others wrong 4/57
[  36s] maths line of 3:  38.0 tok/s | 2.59 words a round | ms: draft 8, M1 works 41, M5 waits 12, M5 works 43 | line broke 16/46 | doubted groups wrong 6/7, others wrong 7/38
[  40s] maths line of 4:  39.3 tok/s | 3.31 words a round | ms: draft 9, M1 works 52, M5 waits 17, M5 works 53 | line broke 14/36 | doubted groups wrong 6/8, others wrong 5/27
[  48s] chat  turns of 4:  16.6 tok/s | 2.14 words a round | ms: draft 8, M1 works 45, M5 waits 54, M5 works 66
[  53s] chat  line of 2:  24.8 tok/s | 1.62 words a round | ms: draft 7, M1 works 38, M5 waits 16, M5 works 36 | line broke 49/74 | doubted groups wrong 9/9, others wrong 19/64
[  60s] chat  line of 3:  19.4 tok/s | 1.86 words a round | ms: draft 8, M1 works 58, M5 waits 29, M5 works 50 | line broke 54/64 | doubted groups wrong 6/6, others wrong 41/57
[  67s] chat  line of 4:  17.7 tok/s | 2.09 words a round | ms: draft 10, M1 works 72, M5 waits 38, M5 works 62 | line broke 51/58 | doubted groups wrong 5/5, others wrong 43/52
[  67s] turns of 4: average 23.1 tok/s
[  67s] line of 2: average 33.8 tok/s
[  67s] line of 3: average 29.6 tok/s
[  67s] line of 4: average 28.5 tok/s
FINISHED 04:14:03
```

## 2026-12-24 22:44 UTC · Add in-flight swapping, test it, then time it on both Macs

```text
[…]
cked 24 restarts 10 swaps 4 same
line RemoteFront 1 groups checked 20 restarts 1 swaps 0 same
line Front 0 groups checked 56 restarts 56 swaps 0 same
line Front 0.5 groups checked 31 restarts 24 swaps 3 same
line Front 0.8 groups checked 24 restarts 10 swaps 6 same
line Front 1 groups checked 20 restarts 1 swaps 0 same
front ready: layers 0-7, 4.1 GB, port 52800
[   4s] loaded, 8 layers there, 32 here, 16.3 GB here
[   8s] code  line of 1:  31.7 tok/s | 1.00 words a round | ms: draft 6, M1 works 18, M5 waits 2, M5 works 22 | line broke 17/119, swapped 0 | doubted groups wrong 0/0, others wrong 0/118
[  12s] code  line of 2:  38.3 tok/s | 1.85 words a round | ms: draft 7, M1 works 29, M5 waits 8, M5 works 32 | line broke 18/65, swapped 0 | doubted groups wrong 5/6, others wrong 5/58
[  17s] code  line of 3:  30.8 tok/s | 2.35 words a round | ms: draft 8, M1 works 47, M5 waits 18, M5 works 46 | line broke 26/51, swapped 0 | doubted groups wrong 10/10, others wrong 10/40
[  20s] code  swap of 2:  41.0 tok/s | 1.85 words a round | ms: draft 7, M1 works 28, M5 waits 6, M5 works 31 | line broke 15/65, swapped 5 | doubted groups wrong 0/0, others wrong 5/64
[  24s] code  swap of 3:  36.2 tok/s | 2.26 words a round | ms: draft 8, M1 works 42, M5 waits 13, M5 works 39 | line broke 19/53, swapped 12 | doubted groups wrong 0/0, others wrong 10/52
[  29s] maths line of 1:  31.6 tok/s | 1.00 words a round | ms: draft 6, M1 works 17, M5 waits 2, M5 works 23 | line broke 10/119, swapped 0 | doubted groups wrong 0/0, others wrong 0/118
[  33s] maths line of 2:  40.2 tok/s | 1.88 words a round | ms: draft 6, M1 works 29, M5 waits 7, M5 works 31 | line broke 18/64, swapped 0 | doubted groups wrong 4/6, others wrong 4/57
[  37s] maths line of 3:  38.3 tok/s | 2.59 words a round | ms: draft 8, M1 works 42, M5 waits 12, M5 works 44 | line broke 16/46, swapped 0 | doubted groups wrong 6/7, others wrong 7/38
[  41s] maths swap of 2:  44.1 tok/s | 1.86 words a round | ms: draft 6, M1 works 27, M5 waits 5, M5 works 29 | line broke 12/64, swapped 8 | doubted groups wrong 0/0, others wrong 1/63
[  44s] maths swap of 3:  41.0 tok/s | 2.48 words a round | ms: draft 8, M1 works 39, M5 waits 10, M5 works 39 | line broke 14/48, swapped 10 | doubted groups wrong 0/0, others wrong 6/47
[  49s] chat  line of 1:  28.3 tok/s | 1.00 words a round | ms: draft 6, M1 works 21, M5 waits 5, M5 works 22 | line broke 41/119, swapped 0 | doubted groups wrong 0/0, others wrong 0/118
[  54s] chat  line of 2:  25.1 tok/s | 1.62 words a round | ms: draft 7, M1 works 38, M5 waits 17, M5 works 37 | line broke 49/74, swapped 0 | doubted groups wrong 9/9, others wrong 19/64
[  61s] chat  line of 3:  19.5 tok/s | 1.86 words a round | ms: draft 8, M1 works 59, M5 waits 31, M5 works 51 | line broke 54/64, swapped 0 | doubted groups wrong 6/6, others wrong 41/57
[  66s] chat  swap of 2:  28.4 tok/s | 1.56 words a round | ms: draft 7, M1 works 35, M5 waits 12, M5 works 32 | line broke 40/77, swapped 17 | doubted groups wrong 0/0, others wrong 17/76
[  72s] chat  swap of 3:  22.8 tok/s | 1.95 words a round | ms: draft 8, M1 works 55, M5 waits 26, M5 works 46 | line broke 47/62, swapped 10 | doubted groups wrong 0/0, others wrong 33/61
[  72s] line of 1: average 30.5 tok/s
[  72s] line of 2: average 34.5 tok/s
[  72s] line of 3: average 29.5 tok/s
[  72s] swap of 2: average 37.8 tok/s
[  72s] swap of 3: average 33.3 tok/s
FINISHED 04:16:30
download: 41 8.5/46.7 GB | 6.8 min | 21 MB/s | ETA 31 min
```

## 2026-12-24 22:49 UTC · Keep both GPUs warm and compare 8 and 10 layers

```text
[…]
broke 17/119, swapped 0 | doubted groups wrong 0/0, others wrong 0/118
[  12s] code  line of 2:  42.4 tok/s | 1.85 words a round | ms: draft 6, M1 works 20, M5 waits 6, M5 works 29 | line broke 18/65, swapped 0 | doubted groups wrong 5/6, others wrong 5/58
[  15s] code  swap of 2:  44.8 tok/s | 1.85 words a round | ms: draft 6, M1 works 20, M5 waits 6, M5 works 28 | line broke 15/65, swapped 5 | doubted groups wrong 0/0, others wrong 5/64
[  19s] maths line of 1:  33.7 tok/s | 1.00 words a round | ms: draft 5, M1 works 14, M5 waits 1, M5 works 21 | line broke 10/119, swapped 0 | doubted groups wrong 0/0, others wrong 0/118
[  23s] maths line of 2:  42.6 tok/s | 1.88 words a round | ms: draft 6, M1 works 20, M5 waits 7, M5 works 29 | line broke 18/64, swapped 0 | doubted groups wrong 4/6, others wrong 4/57
[  27s] maths swap of 2:  46.4 tok/s | 1.86 words a round | ms: draft 6, M1 works 20, M5 waits 4, M5 works 28 | line broke 12/64, swapped 8 | doubted groups wrong 0/0, others wrong 1/63
[  31s] chat  line of 1:  30.1 tok/s | 1.00 words a round | ms: draft 5, M1 works 13, M5 waits 5, M5 works 21 | line broke 41/119, swapped 0 | doubted groups wrong 0/0, others wrong 0/118
[  35s] chat  line of 2:  30.1 tok/s | 1.62 words a round | ms: draft 6, M1 works 20, M5 waits 14, M5 works 29 | line broke 49/74, swapped 0 | doubted groups wrong 9/9, others wrong 19/64
[  40s] chat  swap of 2:  32.6 tok/s | 1.56 words a round | ms: draft 6, M1 works 21, M5 waits 12, M5 works 27 | line broke 40/77, swapped 17 | doubted groups wrong 0/0, others wrong 17/76
[  40s] line of 1: average 32.2 tok/s
[  40s] swap of 2: average 41.3 tok/s
=== 10 layers on the M1, kept warm
[   8s] code  line of 1:  34.5 tok/s | 1.00 words a round | ms: draft 5, M1 works 17, M5 waits 2, M5 works 20 | line broke 12/119, swapped 0 | doubted groups wrong 0/0, others wrong 0/118
[  11s] code  line of 2:  39.6 tok/s | 1.79 words a round | ms: draft 6, M1 works 25, M5 waits 9, M5 works 28 | line broke 22/67, swapped 0 | doubted groups wrong 5/5, others wrong 9/61
[  15s] code  swap of 2:  44.2 tok/s | 1.80 words a round | ms: draft 6, M1 works 25, M5 waits 7, M5 works 26 | line broke 15/66, swapped 9 | doubted groups wrong 0/0, others wrong 4/65
[  19s] maths line of 1:  34.1 tok/s | 1.00 words a round | ms: draft 5, M1 works 17, M5 waits 2, M5 works 20 | line broke 14/119, swapped 0 | doubted groups wrong 0/0, others wrong 0/118
[  23s] maths line of 2:  44.9 tok/s | 1.89 words a round | ms: draft 6, M1 works 25, M5 waits 7, M5 works 28 | line broke 14/63, swapped 0 | doubted groups wrong 3/4, others wrong 4/58
[  26s] maths swap of 2:  46.2 tok/s | 1.86 words a round | ms: draft 6, M1 works 25, M5 waits 6, M5 works 26 | line broke 13/64, swapped 7 | doubted groups wrong 0/0, others wrong 2/63
[  31s] chat  line of 1:  30.5 tok/s | 1.00 words a round | ms: draft 5, M1 works 17, M5 waits 6, M5 works 20 | line broke 38/119, swapped 0 | doubted groups wrong 0/0, others wrong 0/118
[  35s] chat  line of 2:  29.7 tok/s | 1.61 words a round | ms: draft 6, M1 works 25, M5 waits 17, M5 works 28 | line broke 46/74, swapped 0 | doubted groups wrong 11/13, others wrong 18/60
[  39s] chat  swap of 2:  34.1 tok/s | 1.68 words a round | ms: draft 6, M1 works 26, M5 waits 14, M5 works 26 | line broke 35/71, swapped 9 | doubted groups wrong 0/0, others wrong 14/70
[  39s] line of 1: average 33.0 tok/s
[  39s] swap of 2: average 41.5 tok/s
download: 67 13.0/46.7 GB | 11.2 min | 19 MB/s | ETA 29 min
```

## 2026-12-24 22:51 UTC · Prove identical words on the real model; add smart group sizes

```text
All checks passed!
groups of 2, swap False, sure 0: same for 100/100 words | breaks 15, swaps 0, EXACT
groups of 2, swap True, sure 0: same for 100/100 words | breaks 10, swaps 6, EXACT
groups of 4, swap True, sure 0.5: same for 100/100 words | breaks 14, swaps 7, EXACT
groups of 2, swap False, sure 0: same for 100/100 words | breaks 42, swaps 0, EXACT
groups of 2, swap True, sure 0: same for 100/100 words | breaks 36, swaps 15, EXACT
groups of 4, swap True, sure 0.5: same for 100/100 words | breaks 40, swaps 5, EXACT
Ran 1 test in 19.683s
OK
```

## 2026-12-24 22:52 UTC · Time confidence-based group sizes on both Macs

```text
download: 77 16.4/46.7 GB | 12.8 min | 21 MB/s | ETA 24 min
front ready: layers 0-9, 5.1 GB, port 52800
[   3s] loaded, 10 layers there, 30 here, 15.4 GB here
[   7s] code  swap of 2:  43.1 tok/s | 1.80 words a round | ms: draft 6, M1 works 25, M5 waits 6, M5 works 26 | line broke 15/66, swapped 9 | doubted groups wrong 0/0, others wrong 4/65
[  11s] code  sure of 0.3:  34.3 tok/s | 2.59 words a round | ms: draft 8, M1 works 42, M5 waits 27, M5 works 36 | line broke 24/46, swapped 13 | doubted groups wrong 0/0, others wrong 14/45
[  15s] code  sure of 0.5:  40.5 tok/s | 2.77 words a round | ms: draft 8, M1 works 36, M5 waits 22, M5 works 36 | line broke 19/43, swapped 7 | doubted groups wrong 0/0, others wrong 11/42
[  18s] code  sure of 0.7:  42.4 tok/s | 2.65 words a round | ms: draft 7, M1 works 32, M5 waits 19, M5 works 34 | line broke 20/46, swapped 3 | doubted groups wrong 0/0, others wrong 7/45
[  18s]   it says: ''''python\nimport re\n\n\ndef iso8601_duration_to_seconds(duration: str) -> float:\n    """\n    Parse an ISO 8601 duration string and return the total number of seconds.\n\n    Supported components: years, months, days, hours, mi
[  22s] maths swap of 2:  44.8 tok/s | 1.86 words a round | ms: draft 6, M1 works 25, M5 waits 6, M5 works 27 | line broke 13/64, swapped 7 | doubted groups wrong 0/0, others wrong 2/63
[  26s] maths sure of 0.3:  45.0 tok/s | 3.22 words a round | ms: draft 8, M1 works 43, M5 waits 21, M5 works 39 | line broke 15/37, swapped 6 | doubted groups wrong 0/0, others wrong 7/36
[  29s] maths sure of 0.5:  46.9 tok/s | 3.27 words a round | ms: draft 8, M1 works 40, M5 waits 21, M5 works 38 | line broke 16/37, swapped 5 | doubted groups wrong 0/0, others wrong 6/36
[  33s] maths sure of 0.7:  48.3 tok/s | 2.98 words a round | ms: draft 8, M1 works 33, M5 waits 17, M5 works 35 | line broke 17/41, swapped 1 | doubted groups wrong 0/0, others wrong 4/40
[  33s]   it says: '# Train Catch-Up Problem\n\n## Step 1: Calculate the head start of the first train\n\nThe first train leaves at 09:10, and the second train leaves at 09:40.\n\n**Time gap = 30 minutes = 0.5 hours**\n\nDistance covered by the first
[  37s] chat  swap of 2:  33.6 tok/s | 1.68 words a round | ms: draft 6, M1 works 26, M5 waits 13, M5 works 26 | line broke 35/71, swapped 9 | doubted groups wrong 0/0, others wrong 14/70
[  42s] chat  sure of 0.3:  24.0 tok/s | 2.11 words a round | ms: draft 8, M1 works 41, M5 waits 37, M5 works 38 | line broke 46/57, swapped 8 | doubted groups wrong 0/0, others wrong 33/56
[  47s] chat  sure of 0.5:  26.4 tok/s | 1.89 words a round | ms: draft 7, M1 works 32, M5 waits 28, M5 works 32 | line broke 48/64, swapped 9 | doubted groups wrong 0/0, others wrong 24/63
[  52s] chat  sure of 0.7:  28.6 tok/s | 1.65 words a round | ms: draft 7, M1 works 26, M5 waits 19, M5 works 28 | line broke 43/72, swapped 5 | doubted groups wrong 0/0, others wrong 13/71
[  52s]   it says: '# Bringing Up Your Friend\'s Last-Minute Cancels\n\n## Start with empathy, then be honest\n\nHere are some approaches that keep things gentle but clear:\n\n**Use "I" statements**\n- "I\'ve been feeling a bit let down when plans ge
[  52s] swap of 2: average 40.5 tok/s
[  52s] sure of 0.3: average 34.4 tok/s
[  52s] sure of 0.5: average 37.9 tok/s
[  52s] sure of 0.7: average 39.8 tok/s
FINISHED 04:23:30
download: 83 16.6/46.7 GB | 13.8 min | 20 MB/s | ETA 25 min
six:   83 16.6/46.7 GB | 13.8 min | 20 MB/s | ETA 25 min
```

## 2026-12-24 22:57 UTC · Let the guesser roll the model's dice and time it

```text
All checks passed!
Ran 6 tests in 2.648s
OK
front ready: layers 0-9, 5.1 GB, port 52800
[   7s] code  seed 1 own guess:  42.6 tok/s | 1.80 words a round | line broke 12/55, swapped 6
[  10s] code  seed 1 same dice:  40.5 tok/s | 1.83 words a round | line broke 16/54, swapped 6
[  13s] code  seed 2 own guess:  42.4 tok/s | 1.77 words a round | line broke 12/56, swapped 8
[  16s] code  seed 2 same dice:  41.0 tok/s | 1.80 words a round | line broke 16/55, swapped 6
[  20s] maths seed 1 own guess:  41.0 tok/s | 1.83 words a round | line broke 15/54, swapped 3
[  23s] maths seed 1 same dice:  42.0 tok/s | 1.83 words a round | line broke 14/54, swapped 3
[  26s] maths seed 2 own guess:  43.3 tok/s | 1.80 words a round | line broke 12/55, swapped 7
[  29s] maths seed 2 same dice:  41.8 tok/s | 1.74 words a round | line broke 11/57, swapped 8
[  33s] chat  seed 1 own guess:  29.4 tok/s | 1.57 words a round | line broke 37/63, swapped 9
[  37s] chat  seed 1 same dice:  30.9 tok/s | 1.57 words a round | line broke 34/63, swapped 9
[  41s] chat  seed 2 own guess:  28.3 tok/s | 1.50 words a round | line broke 37/66, swapped 13
[  45s] chat  seed 2 same dice:  31.7 tok/s | 1.60 words a round | line broke 34/62, swapped 15
own guess: average 37.8 tok/s
same dice: average 38.0 tok/s
FINISHED 04:28:44
download: 114 25.0/46.7 GB | 19.0 min | 22 MB/s | ETA 17 min
```

## 2026-12-24 23:19 UTC · Find out why the M5 slowed down during the test

```text
[…]
ords a round | ms: draft 8, M1 works 21, M5 waits 2, M5 works 31 | line broke 12/119, swapped 0 | doubted groups wrong 0/0, others wrong 0/118
[  54s] maths line of 2:  32.8 tok/s | 1.89 words a round | ms: draft 8, M1 works 29, M5 waits 6, M5 works 38 | line broke 12/63, swapped 0 | doubted groups wrong 2/3, others wrong 5/59
[  60s] maths line of 3:  30.3 tok/s | 2.64 words a round | ms: draft 11, M1 works 40, M5 waits 13, M5 works 54 | line broke 14/45, swapped 0 | doubted groups wrong 4/4, others wrong 9/40
[  65s] maths swap of 2:  29.4 tok/s | 1.83 words a round | ms: draft 9, M1 works 29, M5 waits 6, M5 works 40 | line broke 14/65, swapped 6 | doubted groups wrong 0/0, others wrong 4/64
[  69s] maths swap of 3:  36.3 tok/s | 2.64 words a round | ms: draft 9, M1 works 39, M5 waits 12, M5 works 46 | line broke 12/45, swapped 4 | doubted groups wrong 0/0, others wrong 9/44
[  84s] chat  line of 1:  17.9 tok/s | 1.00 words a round | ms: draft 9, M1 works 21, M5 waits 5, M5 works 35 | line broke 32/119, swapped 0 | doubted groups wrong 0/0, others wrong 0/118
[  91s] chat  line of 2:  17.9 tok/s | 1.63 words a round | ms: draft 11, M1 works 30, M5 waits 16, M5 works 53 | line broke 41/73, swapped 0 | doubted groups wrong 15/15, others wrong 11/57
[  98s] chat  line of 3:  19.8 tok/s | 2.12 words a round | ms: draft 11, M1 works 40, M5 waits 27, M5 works 52 | line broke 42/56, swapped 0 | doubted groups wrong 8/8, others wrong 23/47
[ 105s] chat  swap of 2:  19.1 tok/s | 1.59 words a round | ms: draft 10, M1 works 30, M5 waits 15, M5 works 44 | line broke 43/75, swapped 13 | doubted groups wrong 0/0, others wrong 18/74
[ 113s] chat  swap of 3:  16.1 tok/s | 2.16 words a round | ms: draft 18, M1 works 40, M5 waits 22, M5 works 75 | line broke 33/55, swapped 15 | doubted groups wrong 0/0, others wrong 13/54
[ 113s] swap of 2: average 26.3 tok/s
[ 113s] swap of 3: average 27.9 tok/s
M5 pressure 1
total = 3072.00M  used = 2139.44M  free = 932.56M  (encrypted)
M1 pressure 1
=== 04:49:38 +1689s FINISHED
M5 now: pressure 1, free 86%
total = 3072.00M  used = 2139.44M  free = 932.56M  (encrypted)
Note: No thermal warning level has been recorded
Note: No performance warning level has been recorded
Note: No CPU power status has been recorded
Pages free:                                  1492621.
Pages wired down:                             191975.
File-backed pages:                            151443.
Pages stored in compressor:                   164401.
Pages occupied by compressor:                  65854.
Pageouts:                                      51609.
Swapouts:                                    2090307.
Pages tag-storage free:                         7538.
Pages tag-storage non-tag wired:                 109.
0.7 GB 1.2% /System/Library/Frameworks/WebKit.framework/Versions/A/XPCServices/com
0.2 GB 1.5% /Applications/Search.app/Contents/MacOS/Search
0.1 GB 3.7% /System/Library/PrivateFrameworks/SkyLight.framework/Resources/WindowS
0.1 GB 0.0% /System/Library/CoreServices/ControlCenter.app/Contents/MacOS/ControlC
0.1 GB 0.0% /Applications/Cloudflare WARP.app/Contents/Resources/CloudflareWARP
0.1 GB 1.2% /System/Library/Frameworks/WebKit.framework/Versions/A/XPCServices/com
0.1 GB 0.0% /System/Library/PrivateFrameworks/MediaAnalysis.framework/Versions/A/m
0.0 GB 0.1% /Applications/BetterDisplay.app/Contents/MacOS/BetterDisplay
0.0 GB 0.0% /System/Applications/Siri AI.app/Contents/MacOS/Siri AI
(id=<id>) 80%; AC attached;
0 thermal log lines
```

## 2026-12-24 23:20 UTC · Time one long 6-bit answer, with and without keep-busy

```text
All checks passed!
front ready: layers 0-9, 7.6 GB, port 52800
warm  100 words    6s:  21.2 tok/s | ms a round: draft 9, table 11.9, M5 waits 16, M5 works 39 | breaks 38/62
warm  200 words   10s:  21.5 tok/s | ms a round: draft 9, table 12.1, M5 waits 17, M5 works 40 | breaks 40/60
warm  301 words   15s:  21.1 tok/s | ms a round: draft 9, table 11.8, M5 waits 16, M5 works 39 | breaks 40/63
warm  401 words   20s:  21.0 tok/s | ms a round: draft 9, table 12.0, M5 waits 16, M5 works 39 | breaks 40/62
warm  500 words   25s:  20.3 tok/s | ms a round: draft 9, table 12.0, M5 waits 16, M5 works 39 | breaks 42/65
warm  600 words   29s:  21.5 tok/s | ms a round: draft 9, table 12.9, M5 waits 12, M5 works 39 | breaks 31/63
warm  700 words   34s:  22.7 tok/s | ms a round: draft 9, table 13.0, M5 waits 11, M5 works 40 | breaks 27/60
warm: whole answer 21.3 tok/s, 700 words
rest  100 words    5s:  22.9 tok/s | ms a round: draft 8, table 7.6, M5 waits 17, M5 works 37 | breaks 38/62
rest  200 words   10s:  22.8 tok/s | ms a round: draft 9, table 7.6, M5 waits 18, M5 works 38 | breaks 40/60
rest  301 words   14s:  22.7 tok/s | ms a round: draft 8, table 7.3, M5 waits 17, M5 works 37 | breaks 40/63
rest  401 words   19s:  22.5 tok/s | ms a round: draft 8, table 7.5, M5 waits 18, M5 works 38 | breaks 40/62
rest  500 words   23s:  21.7 tok/s | ms a round: draft 8, table 7.3, M5 waits 18, M5 works 37 | breaks 42/65
rest  600 words   27s:  23.4 tok/s | ms a round: draft 9, table 8.1, M5 waits 13, M5 works 38 | breaks 31/63
```

## 2026-12-24 23:23 UTC · Compare four variants on one 6-bit answer

```text
front ready: layers 0-9, 7.6 GB, port 52800
warm  100 words    5s:  24.3 tok/s | ms a round: draft 8, table 2.5, M5 waits 19, M5 works 37 | breaks 38/62
warm  200 words    9s:  24.5 tok/s | ms a round: draft 8, table 2.8, M5 waits 20, M5 works 37 | breaks 40/60
warm  300 words   13s:  23.9 tok/s | ms a round: draft 8, table 2.9, M5 waits 19, M5 works 36 | breaks 40/63
warm: whole answer 24.2 tok/s, 300 words
first1  100 words    5s:  24.2 tok/s | ms a round: draft 8, table 3.1, M5 waits 10, M5 works 31 | breaks 38/78
first1  200 words    9s:  24.6 tok/s | ms a round: draft 8, table 3.2, M5 waits 9, M5 works 32 | breaks 33/77
first1  300 words   13s:  24.1 tok/s | ms a round: draft 8, table 3.0, M5 waits 8, M5 works 32 | breaks 32/81
first1: whole answer 24.2 tok/s, 300 words
three  101 words    6s:  20.1 tok/s | ms a round: draft 9, table 5.4, M5 waits 37, M5 works 45 | breaks 46/51
three  201 words   11s:  21.6 tok/s | ms a round: draft 9, table 4.9, M5 waits 30, M5 works 44 | breaks 38/53
three  300 words   16s:  19.3 tok/s | ms a round: draft 9, table 5.8, M5 waits 35, M5 works 46 | breaks 45/54
three: whole answer 20.2 tok/s, 300 words
rest  100 words    5s:  24.2 tok/s | ms a round: draft 8, table 2.4, M5 waits 19, M5 works 37 | breaks 38/62
rest  200 words    9s:  23.8 tok/s | ms a round: draft 9, table 2.8, M5 waits 20, M5 works 38 | breaks 40/60
rest  300 words   14s:  22.2 tok/s | ms a round: draft 9, table 3.0, M5 waits 19, M5 works 40 | breaks 40/63
rest: whole answer 23.3 tok/s, 300 words
warm  100 words    6s:  20.8 tok/s | ms a round: draft 10, table 4.1, M5 waits 19, M5 works 45 | breaks 38/62
warm  200 words   11s:  20.9 tok/s | ms a round: draft 10, table 6.6, M5 waits 19, M5 works 44 | breaks 40/60
warm  300 words   16s:  19.0 tok/s | ms a round: draft 12, table 6.8, M5 waits 18, M5 works 46 | breaks 40/63
warm: whole answer 20.1 tok/s, 300 words
FINISHED 04:54:57
```

## 2026-12-24 23:25 UTC · Fair 6-bit test with a cool M5: turns against parallel

```text
All checks passed!
front ready: layers 0-9, 7.6 GB, port 52800
[   5s] loaded, 10 layers there, 30 here, 22.5 GB here
[  11s] code  turns of 4:  22.1 tok/s | 2.70 words a round | ms: draft 9, M1 works 49, M5 waits 57, M5 works 57
[  16s] code  swap of 2:  27.9 tok/s | 1.72 words a round | ms: draft 9, M1 works 29, M5 waits 7, M5 works 40 | line broke 17/69, swapped 9 | doubted groups wrong 0/0, others wrong 9/68
[  16s]   it says: ''''python\nimport re\nfrom typing import Union\n\n\ndef iso8601_duration_to_seconds(duration: str) -> Union[int, float]:\n    """\n    Parse an ISO 8601 duration string and convert it to seconds.\n\n    Support
[  22s] maths turns of 4:  27.3 tok/s | 3.33 words a round | ms: draft 9, M1 works 48, M5 waits 57, M5 works 57
[  27s] maths swap of 2:  28.8 tok/s | 1.83 words a round | ms: draft 10, M1 works 29, M5 waits 7, M5 works 43 | line broke 14/65, swapped 6 | doubted groups wrong 0/0, others wrong 4/64
[  27s]   it says: '# Train Catch-Up Problem\n\n## Given Information\n- **Train 1:** Departs at 09:10, speed = 72 km/h\n- **Train 2:** Departs at 09:40, speed = 96 km/h, same track and direction\n\n---\n\n## Step 1: Find the head 
[  34s] chat  turns of 4:  19.9 tok/s | 2.55 words a round | ms: draft 9, M1 works 50, M5 waits 60, M5 works 59
[  40s] chat  swap of 2:  21.1 tok/s | 1.59 words a round | ms: draft 10, M1 works 29, M5 waits 16, M5 works 41 | line broke 43/75, swapped 13 | doubted groups wrong 0/0, others wrong 18/74
[  40s]   it says: '# Bringing It Up Without Conflict\n\n## Start with the right mindset\n- Assume there might be a reason you don\'t know about (stress, energy, something personal)\n- Aim for **curiosity**, not accusation\n\n## U
[  40s] turns of 4: average 23.1 tok/s
[  40s] swap of 2: average 26.0 tok/s
FINISHED 04:56:29
```

## 2026-12-25 00:44 UTC · Wait for the model to be ready, then measure speed through Pier

```text
[  63s] M1 shows: loading  on the M5 | its part: ('member', 'loading', None, [30, 10], None) | M5: ('coordinator', 'loading', None, None) | 2.4 of 7.6 GB, ETA 135s
[  79s] M1 shows: loading  on the M5 | its part: ('member', 'loading', None, [30, 10], None) | M5: ('coordinator', 'loading', None, None) | 3.0 of 7.6 GB, ETA 123s
[  94s] M1 shows: loading  on the M5 | its part: ('member', 'loading', None, [30, 10], None) | M5: ('coordinator', 'loading', None, None) | 3.6 of 7.6 GB, ETA 102s
[ 110s] M1 shows: loading  on the M5 | its part: ('member', 'loading', None, [30, 10], None) | M5: ('coordinator', 'loading', None, None) | 4.1 of 7.6 GB, ETA 95s
[ 125s] M1 shows: loading  on the M5 | its part: ('member', 'loading', None, [30, 10], None) | M5: ('coordinator', 'loading', None, None) | 4.8 of 7.6 GB, ETA 73s
[ 141s] M1 shows: loading  on the M5 | its part: ('member', 'loading', None, [30, 10], None) | M5: ('coordinator', 'loading', None, None) | 5.3 of 7.6 GB, ETA 62s
[ 156s] M1 shows: loading  on the M5 | its part: ('member', 'loading', None, [30, 10], None) | M5: ('coordinator', 'loading', None, None) | 5.9 of 7.6 GB, ETA 44s
[ 172s] M1 shows: loading  on the M5 | its part: ('member', 'loading', None, [30, 10], None) | M5: ('coordinator', 'loading', None, None) | 6.6 of 7.6 GB, ETA 26s
[ 188s] M1 shows: loading  on the M5 | its part: ('member', 'loading', None, [30, 10], None) | M5: ('coordinator', 'loading', None, None) | 7.1 of 7.6 GB, ETA 13s
[ 197s] M1 shows: loading  on the M5 | its part: ('member', 'ready', None, [30, 10], [0, 9]) | M5: ('coordinator', 'loading', None, None) 
[ 201s] M1 shows: ready  on the M5 | its part: ('member', 'ready', None, [30, 10], [0, 9]) | M5: ('coordinator', 'ready', [10, 39], None) 
ERROR {'error': {'message': 'There is no Stream(gpu, 0) in current thread.'}}
ERROR {'error': {'message': 'There is no Stream(gpu, 0) in current thread.'}}
code   -1.0 tokens/s, first word after 0.00 s, 0 tokens, ended: None | ''
ERROR {'error': {'message': 'There is no Stream(gpu, 0) in current thread.'}}
maths  -1.0 tokens/s, first word after 0.00 s, 0 tokens, ended: None | ''
ERROR {'error': {'message': 'There is no Stream(gpu, 0) in current thread.'}}
chat   -1.0 tokens/s, first word after 0.00 s, 0 tokens, ended: None | ''
average -1.0 tokens/s
ERROR {'error': {'message': 'There is no Stream(gpu, 0) in current thread.'}}
 -1.0 tokens/s, first word after 0.00 s, prompt None | ''
ERROR {'error': {'message': 'There is no Stream(gpu, 0) in current thread.'}}
 -1.0 tokens/s, first word after 0.00 s, prompt None | ''
ERROR {'error': {'message': 'There is no Stream(gpu, 0) in current thread.'}}
 -1.0 tokens/s, first word after 0.00 s, prompt None | ''
```

## 2026-12-25 00:46 UTC · Fix the early ready message, restart both Macs, load the 6-bit and measure through Pier

```text
Ran 3 tests in 6.181s
OK
4/15 M1 sees [("the M5", 'laptop', 'usb', '<ip>', 0.6, True)] | M5 sees [('the M1', 'la
[   0s] {"error": {"message": "AtomicChat/Qwen4-35B-A3B-Uncensored-MLX-AD-6bit isn't downloaded", "type": "invalid_request_error"}}
503 b'{"error": {"message": "No model is loaded", "type": "server_error"}}'

Fetching 2 files:   0%|          | 0/2 [00:00<?, ?it/s]
Fetching 2 files: 100%|██████████| 2/2 [00:00<00:00, 1481.56it/s]
rank 0: layers 10-39, 22.55 GB
```

## 2026-12-25 00:48 UTC · Commit, then test the 4-bit model and ordinary models in every mode

```text
== 4-bit, pressed on the M1
[   0s] pressed play
[   0s] M1 shows: ready  on the M5 | its part: None | M5: ('coordinator', 'ready', [10, 39], None) 
503 b'{"error": {"message": "The model is still loading", "type": "server_error"}}'
(nothing above = the M1 is free)
== ordinary model, this Mac
[   0s] pressed play
[   0s] M1 shows: loading  on None | its part: None | M5: ('coordinator', 'loading', None, None) 
[   1s] M1 shows: ready  on None | its part: None | M5: ('coordinator', 'loading', None, None) 
156.4 tokens/s, first word after 1.43 s, prompt 48 | 'To say hi to your cat Biscuit and give her a treat, you can say: "Hi Biscuit, you look so happy 
157.6 tokens/s, first word after 0.09 s, prompt 138 | 'To find out how many grams of food Biscuit eats per day, you can calculate 5% of her 4.2 kg wei
158.9 tokens/s, first word after 0.14 s, prompt 254 | "My cat's name is Biscuit. I told you she weighs 4.2 kg."
== ordinary model, split over both
[   1s] pressed play
[   1s] M1 shows: loading  on None | its part: ('coordinator', 'loading', None, [1, 23], None) | M5: ('coordinator', 'loading', None, None) 
[   3s] M1 shows: loading  on None | its part: ('coordinator', 'loading', None, [1, 23], None) | M5: ('member', 'loading', None, None) 
[   4s] M1 shows: ready  on None | its part: ('coordinator', 'ready', None, [1, 23], [23, 23]) | M5: ('member', 'loading', None, None) 
 -3.7 tokens/s, first word after 0.97 s, prompt None | "Dear Biscuit, I hope you're having a wonderful day! I'm here to say hi to you. How are you doi
 -5.1 tokens/s, first word after 0.15 s, prompt None | '5% of her weight in food per day is 0.05 * 4.2 kg = 0.21 kg. Therefore, she eats 0.21 kg of fo
-11.8 tokens/s, first word after 0.03 s, prompt None | "Your cat's name is Biscuit, and you mentioned that she weighs 4.2 kg."
{"ok": true}
after stop: idle None [("the M5", 'idle', None)]
```

## 2026-12-25 00:48 UTC · Fix switching between Macs and test the 4-bit model on the M5 alone, started from the M1

```text
All checks passed!
4/15 M1 sees [("the M5", 'laptop', 'usb', '<ip>', 0.4, True)] | M5 sees [('user’s M
== small one here, then 4-bit on the M5
[   1s] M1 shows: ready  on None | its part: None | M5: (None, 'idle', None, None) 
[   0s] pressed play
[   0s] M1 shows: loading  on the M5 | its part: None | M5: ('coordinator', 'loading', None, None) 
[   7s] M1 shows: ready  on the M5 | its part: None | M5: ('coordinator', 'ready', [0, 39], None) 
(nothing above = the M1 is free)
code   46.9 tokens/s, first word after 0.44 s, 120 tokens, ended: length | ''''python\nimport re\n\n\ndef iso8601_duration_to_seconds(duration: str) -'
maths  51.0 tokens/s, first word after 0.60 s, 120 tokens, ended: length | '# Train Catch-Up Problem\n\n## Step 1: Find the head start of the first '
chat   31.4 tokens/s, first word after 0.36 s, 120 tokens, ended: length | "# Bringing Up Your Friend's Canceling Habit\n\n## Start with empathy, th"
average 43.1 tokens/s
 29.3 tokens/s, first word after 0.49 s, prompt 63 | 'Hi Biscuit! 🐱 You sound like a lovely, healthy kitty at 4.2 kg. Give her some scritches from me!'
 56.2 tokens/s, first word after 0.52 s, prompt 126 | '5% of 4.2 kg = 0.21 kg, which is **210 grams** of food per day.'
 49.1 tokens/s, first word after 0.50 s, prompt 184 | "Your cat's name is **Biscuit**, and she weighs **4.2 kg**."
rank 0: answered: read 44 of 44 tokens in 0.35 s, wrote 120 at 31.4 a second, peak 20.8 GB
rank 0: answered: read 63 of 63 tokens in 0.48 s, wrote 32 at 29.3 a second, peak 20.8 GB
rank 0: answered: read 68 of 126 tokens in 0.51 s, wrote 30 at 50.0 a second, peak 20.8 GB
rank 0: answered: read 63 of 184 tokens in 0.49 s, wrote 20 at 49.1 a second, peak 20.8 GB
== back to the small one here: the M5 must let go
[   1s] M1 shows: ready  on None | its part: None | M5: (None, 'idle', None, None) 
(nothing above = the M5 let go)
```

## 2026-12-25 00:53 UTC · Switch the layers to running mode and measure reading again

```text
[   4s] loaded, 8192 real tokens
[   4s]     8 tokens in passes of    8: table     3 ms, model     52 ms =   146 tokens/s
[   4s]    32 tokens in passes of   32: table     8 ms, model    124 ms =   243 tokens/s
[   5s]   128 tokens in passes of  128: table    39 ms, model    235 ms =   467 tokens/s
[   6s]   512 tokens in passes of  512: table   141 ms, model    696 ms =   612 tokens/s
[   9s]  2048 tokens in passes of  512: table   515 ms, model   2796 ms =   618 tokens/s
[  12s]  2048 tokens in passes of 1024: table   441 ms, model   2443 ms =   710 tokens/s
[  14s]  2048 tokens in passes of 2048: table   452 ms, model   2299 ms =   745 tokens/s
[  16s] linear_attention: 30 layers, 17.4 ms each for 512 tokens, of which the experts 8.6 ms; slowest 25.6
[  16s] full_attention: 10 layers, 14.8 ms each for 512 tokens, of which the experts 8.6 ms; slowest 15.3
```

## 2026-12-25 00:55 UTC · Make the drafter lookup work offline, then measure group sizes on one and two Macs

```text
All checks passed!
[   5s] loaded, 0 layers there
[  14s] code  tokens/s by size | 3:  57.0 | 4:  60.3 | 5:  58.6 | 6:  58.8 | 8:  67.8 | same words for 52 of 100
[  22s] maths tokens/s by size | 3:  63.9 | 4:  74.3 | 5:  77.1 | 6:  75.2 | 8: 100.0 | same words for 96 of 100
[  35s] chat  tokens/s by size | 3:  48.9 | 4:  41.6 | 5:  41.9 | 6:  39.1 | 8:  37.5 | same words for 3 of 100
[  35s] average | 3: 56.6 | 4: 58.7 | 5: 59.2 | 6: 57.7 | 8: 68.4
[   6s] loaded, 10 layers there
[  16s] code  tokens/s by size | 2:  35.1 | 3:  37.9 | 4:  30.2 | same words for 61 of 100
[  26s] maths tokens/s by size | 2:  36.2 | 3:  41.4 | 4:  40.9 | same words for 100 of 100
[  39s] chat  tokens/s by size | 2:  27.4 | 3:  23.5 | 4:  25.2 | same words for 37 of 100
[  39s] average | 2: 32.9 | 3: 34.3 | 4: 32.1
    raise ConnectionError("The other Mac closed the connection")
ConnectionError: The other Mac closed the connection
```

## 2026-12-25 00:56 UTC · Compare group sizes at full precision on the M5

```text
[   9s] loaded, 0 layers there
[  18s] code  tokens/s by size | 2:  30.4 | 4:  35.3 | 8:  27.5 | same words for 80 of 80
[  26s] maths tokens/s by size | 2:  31.7 | 4:  41.8 | 8:  41.1 | same words for 80 of 80
[  38s] chat  tokens/s by size | 2:  25.1 | 4:  24.8 | 8:  18.4 | same words for 80 of 80
[  38s] average | 2: 29.1 | 4: 34.0 | 8: 29.0
```

## 2026-12-25 00:59 UTC · Measure which Mac waits, and run the tests while the M5 cools

```text
6:29  up 8 days, 15:48, 1 user, load averages: 2.96 3.42 2.85
All checks passed!
FAIL: test_everything (tests.test_qwen4.TwoMacs.test_everything) [one Mac] (right=0.9)
  File "~/Developer/pier-two-mac/engine/tests/test_qwen4.py", line 285, in test_everything
AssertionError: 14 not less than 14
FAIL: test_everything (tests.test_qwen4.TwoMacs.test_everything) [one Mac] (right=1)
  File "~/Developer/pier-two-mac/engine/tests/test_qwen4.py", line 285, in test_everything
AssertionError: 14 not less than 14
Ran 18 tests in 42.439s
FAILED (failures=2)
```

## 2026-12-25 01:01 UTC · End the stuck App Store process on the M5, let it cool, then measure the 6-bit split

```text
2403   top           6.7 
0      kernel_task   1.3 
99825  python3.13    1.2 
922    BetterDisplay 0.7 
1      launchd       0.7 
 -InternalBattery-0 (id=<id>)	80%; AC attached; not charging present: true
=== 6-bit, 10 layers on the M1
[  10s] loaded, 10 layers there, one more word costs 0.437 of a group
[  18s] code  tokens/s by size | own:  37.9 (2.07 a round, right 0.76, 55 ms a round, M5 waits 19%) | 2:  36.3 (1.68 a round, right 0.90, 46 ms a round, M5 waits 13%) | 3:  39.7 (2.28 a round, right 0.83, 57 ms a round, M5 waits 22%) | same words for 61 of 90
[  27s] maths tokens/s by size | own:  40.0 (2.17 a round, right 0.77, 54 ms a round, M5 waits 19%) | 2:  38.5 (1.82 a round, right 0.77, 47 ms a round, M5 waits 16%) | 3:  42.9 (2.47 a round, right 0.81, 58 ms a round, M5 waits 21%) | same words for 90 of 90
[  37s] chat  tokens/s by size | own:  31.5 (1.65 a round, right 0.74, 52 ms a round, M5 waits 22%) | 2:  29.9 (1.62 a round, right 0.67, 54 ms a round, M5 waits 26%) | 3:  26.5 (1.98 a round, right 0.60, 75 ms a round, M5 waits 34%) | same words for 36 of 90
[  37s] average | own: 36.5 | 2: 34.9 | 3: 36.4
```

## 2026-12-25 01:06 UTC · Run the 6-bit split through Pier, crash it mid-answer, and press play again

```text
=== start both
1/15 M1 sees  | M5 sees 
2/15 M1 sees  | M5 sees []
3/15 M1 sees [] | M5 sees []
4/15 M1 sees [("the M5", 'laptop', 'usb', '<ip>', 0.8, True)] | M5 sees [('the M1', 'laptop', 'usb', '<ip>', 0.7, True)]
=== play the 6-bit
[   0s] pressed play
[   0s] M1 shows: loading  on the M5 | its part: ('member', 'loading', None, [30, 10], None) | M5: ('coordinator', 'loading', None, None) 
[   4s] M1 shows: loading  on the M5 | its part: ('member', 'ready', None, [30, 10], [0, 9]) | M5: ('coordinator', 'loading', None, None) 
[  13s] M1 shows: ready  on the M5 | its part: ('member', 'ready', None, [30, 10], [0, 9]) | M5: ('coordinator', 'ready', [10, 39], None) 
=== speed
code   35.8 tokens/s, first word after 0.50 s, 120 tokens, ended: length | ''''python\nimport re\nfrom typing import Union\n\n\ndef iso8601_duration_to'
maths  42.0 tokens/s, first word after 0.70 s, 120 tokens, ended: length | '# Train Catch-Up Problem\n\n## Given Information\n- **Train 1:** Departs '
chat   30.8 tokens/s, first word after 0.41 s, 120 tokens, ended: length | '# Bringing It Up Without Starting a Fight\n\n## Set the Right Tone\n\n- **'
average 36.2 tokens/s
 29.5 tokens/s, first word after 0.56 s, prompt 63 | "Hi Biscuit! 🐱 You're a lovely little thing at 4.2 kg. Hope you and your human are having a great day!"
 39.6 tokens/s, first word after 0.79 s, prompt 127 | '5% of 4.2 kg = 0.05 × 4200 g = **210 grams per day**.\n\n(Note: 5% seems quite high for a cat — you might want to double-check with your vet!)'
 51.0 tokens/s, first word after 0.75 s, prompt 209 | "Your cat's name is **Biscuit**, and she weighs **4.2 kg**."
the app shows: {'state': 'ready', 'last_tps': 29.43635897087238, 'served': 5, 'tokens_out': 412, 'loaded_at': 1798160778.403347, 'error': None}
=== crash
[ 4.1s] killing 21451 ~/Developer/pier-two-mac/engine/.venv/bin/python -m pierd.qwen4.worker
[ 5.3s] client: 68 chunks, the last one: data: {"error": {"message": "Lost the connection to the M5", "type": "server_error"}}
[ 7.4s] M1 shows: error | Lost the connection to the other Mac | on the M5 | last speed 50.96454177381303
[ 7.4s] other Mac: error | Lost the connection to the other Mac | role coordinator
=== play again
[   0s] pressed play
[   0s] M1 shows: loading  on the M5 | its part: ('member', 'loading', None, [30, 10], None) | M5: ('coordinator', 'loading', None, None) 
[   5s] M1 shows: loading  on the M5 | its part: ('member', 'ready', None, [30, 10], [0, 9]) | M5: ('coordinator', 'loading', None, None) 
[  13s] M1 shows: ready  on the M5 | its part: ('member', 'ready', None, [30, 10], [0, 9]) | M5: ('coordinator', 'ready', [10, 39], None) 
stop at 12: '1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, ' stop
seeds 5, 5, 6: ['**Tranquility Roast** — where the brew is dark and the craters are bigger.', '**Tranquility Roast** — where the brew is dark and the craters are bigger.', 'Tranquility Beans'] same
```

## 2026-12-25 01:08 UTC · Run the app from the DMG and play both models with its bundled engine

```text
# picture of Pier's window only
osascript -e 'tell application "Pier" to activate' ; sleep 1
ID=$(swift - 2>/dev/null <<'SW'
import CoreGraphics
let l = CGWindowListCopyWindowInfo([.optionOnScreenOnly], kCGNullWindowID) as! [[String: Any]]
for w in l where (w["kCGWindowOwnerName"] as? String) == "Pier" && ((w["kCGWindowLayer"] as? Int) ?? 1) == 0 { print(w["kCGWindowNumber"]!); break }
SW
)
screencapture -x -o -l "$ID" "$1" && sips -Z 1500 "$1" >/dev/null && echo "window $ID -> $1"
4/15 M1 sees [("the M5", 'laptop', 'usb', '<ip>', 0.6, True)] | M5 sees [('the M1', 'laptop', 'usb', '<ip>', 0.7, True)]
/dev/disk5s1        	Apple_HFS                      	SCRATCH/mnt
"disk5" ejected.
signature fine
engine up after 8 s: SCRATCH/fromdmg/Pier.app/Contents/Resources/python/bin/python3.13 -m pierd
sees the M5: 1
=== 4-bit
[   0s] pressed play
[   0s] M1 shows: loading  on the M5 | its part: None | M5: ('coordinator', 'loading', None, None) 
[  10s] M1 shows: ready  on the M5 | its part: None | M5: ('coordinator', 'ready', [0, 39], None) 
code   55.6 tokens/s, first word after 0.25 s, 120 tokens, ended: length | ''''python\nimport re\n\n\ndef iso8601_duration_to_seconds(duration: str) -'
maths  74.4 tokens/s, first word after 0.33 s, 120 tokens, ended: length | '# Train Catch-Up Problem\n\n## Step 1: Find the head start of the first '
chat   45.7 tokens/s, first word after 0.21 s, 120 tokens, ended: length | "# Bringing Up Your Friend's Canceling Habit\n\n## Start with empathy, th"
average 58.6 tokens/s
=== 6-bit
[   0s] pressed play
[   0s] M1 shows: loading  on the M5 | its part: ('member', 'loading', None, [30, 10], None) | M5: ('coordinator', 'loading', None, None) 
[   5s] M1 shows: loading  on the M5 | its part: ('member', 'ready', None, [30, 10], [0, 9]) | M5: ('coordinator', 'loading', None, None) 
[  16s] M1 shows: ready  on the M5 | its part: ('member', 'ready', None, [30, 10], [0, 9]) | M5: ('coordinator', 'ready', [10, 39], None) 
code   34.1 tokens/s, first word after 0.51 s, 120 tokens, ended: length | ''''python\nimport re\nfrom typing import Union\n\n\ndef iso8601_duration_to'
maths  39.6 tokens/s, first word after 0.72 s, 120 tokens, ended: length | '# Train Catch-Up Problem\n\n## Given Information\n- **Train 1:** Departs '
chat   29.1 tokens/s, first word after 0.43 s, 120 tokens, ended: length | '# Bringing It Up Without Starting a Fight\n\n## Set the Right Tone\n\n- **'
average 34.3 tokens/s
thinking 14 characters: '17 * 23 = 391.' | answer '391' | 51.4 tokens/s, ended: stop
workers on the M1: 22683 SCRATCH/fromdmg/Pier.app/Contents/Resources/python/bin/python3.13 -m pierd.qwen4.worker
window 40245 -> SCRATCH/ui-dmg.png
signature still fine after running
```

## 2026-12-25 01:10 UTC · Measure a long answer and a long prompt on the 6-bit split

```text
long answer: 1300 tokens at 24.4 a second; per 250 tokens: 25 22 28 24 24 24
long prompt: 4036 tokens, first word after 11.6 s (347 a second) | "This file implements a Pier node's HTTP server and routing logic, exposing an OpenAI-compatible API (`/v1/*`) for chat/completion requests and a control API (`/"
rank 0: answered: read 53 of 53 tokens in 2.10 s, wrote 1300 at 24.4 a second, 1.5 a round, waited 31%, peak 23.1 GB
rank 0: answered: read 4036 of 4036 tokens in 11.62 s, wrote 80 at 22.3 a second, 1.5 a round, waited 30%, peak 24.3 GB
```

## 2026-12-25 01:11 UTC · Measure the long answer on the 4-bit and read the README meanwhile

```text
[…]
s it needs.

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
======
 engine/pierd/server.py     |  2 +-
 engine/tests/test_pierd.py | 17 +++++++++++++++++
 2 files changed, 18 insertions(+), 1 deletion(-)
app/Sources/Engine.swift:284:        guard let models = try? await get("/pier/models/local", as: [LocalModel].self) else { return }
app/Sources/Engine.swift:292:        var c = URLComponents(string: "/pier/models/search")!
app/Sources/Engine.swift:361:    func download(_ repo: String) { Task { await post("/pier/models/download", ["repo": repo]) } }
app/Sources/Engine.swift:362:    func cancel(_ repo: String) { Task { await post("/pier/models/cancel", ["repo": repo]) } }
app/Sources/Engine.swift:363:    func delete(_ repo: String) { Task { await post("/pier/models/delete", ["repo": repo]) } }
app/Sources/ModelBrowser.swift:3:/// Search mlx-community, download, load, delete.
app/Sources/ModelBrowser.swift:226:                    ChromeCircleButton(symbol: "trash", help: "Delete from this Mac") { confirmDelete = true }
app/Sources/ModelBrowser.swift:230:                                PopoverItem("Delete \(Fmt.modelName(model.repo))") { engine.delete(model.repo) }
engine/pierd/server.py:293:                if url.path == "/pier/models/local":
engine/pierd/server.py:295:                if url.path == "/pier/models/search":
engine/pierd/server.py:356:                elif path == "/pier/models/download":
engine/pierd/server.py:358:                elif path == "/pier/models/cancel":
engine/pierd/server.py:361:                elif path == "/pier/models/delete":
engine/pierd/server.py:364:                    models.delete(repo)
=== 4-bit
[  10s] M1 shows: ready  on the M5 | its part: None | M5: ('coordinator', 'ready', [0, 39], None) 
long answer: 1286 tokens at 39.3 a second; per 250 tokens: 46 42 43 35 35 38
long prompt: 4036 tokens, first word after 7.5 s (540 a second) | 'This file implements the HTTP server for a multi-Mac AI model serving system called "Pier," handling OpenAI-compatible chat/completion APIs, model loading and c'
{'state': 'ready', 'active': 0, 'served': 2, 'last_tps': 26.1218690410989, 'error': None} on the M5
rank 0: answered: read 53 of 53 tokens in 0.34 s, wrote 1286 at 39.3 a second, 1.9 a round, waited 0%, peak 20.7 GB
rank 0: answered: read 4036 of 4036 tokens in 7.46 s, wrote 52 at 25.2 a second, 1.7 a round, waited 0%, peak 22.0 GB
```

## 2026-12-25 09:44 UTC · Start from the chat, then time the same story in the window and through the API

```text
283:                                   delete: { chat.delete(c); if chat.saved.isEmpty { isPresented = false } })
297:    let delete: () -> Void
308:            SmallButton(symbol: "trash", help: "Delete this chat", action: delete).opacity(isHovering ? 1 : 0)
AXButton | Back to the cluster | 
AXButton | Thought for 2 s | 
AXButton | Copy the answer | 
AXButton | Copy the answer | 
AXButton | Load Qwen4-35B-A3B-Uncensored-MLX-AD-6bit | 
AXButton | Think before answering | Off
AXButton | Send | 
AXButton | Copy the API address | 
AXButton | Copy a test request | 
start button: Load Qwen4-35B-A3B-Uncensored-MLX-AD-6bit
press Load Qwen4-35B-A3B-Uncensored-MLX-AD-6bit: ok
ready after 15 s
press New chat: ok
type: ok
press Send: ok
Pier             18.6
WindowServer     12.2
AXStaticText |  | 21 tokens a second
API: 809 tokens, 22.0 a second
```

## 2026-12-25 09:57 UTC · Freeze the M5's Pier during an answer, then play again

```text
[15.4s] load -> ready  15s
[19.6s] frozen: 81868 82569 zsh:kill:1: illegal pid: 81868\n82569

[74.9s] client ended after 964 pieces; last: data: [DONE]
[74.9s] noticed 55 s after the freeze
[74.9s] M1 shows: ready | None
[74.9s] M5 is back, playing again
[89.1s] load -> ready  14s
S    81857 /Applications/Pier.app/Contents/MacOS/Pier
S    81868 /Applications/Pier.app/Contents/Resources/python/bin/python3.13 -m pierd
```

## 2026-12-25 09:58 UTC · Rerun the freeze test with the command fixed

```text
[14.6s] load -> ready  15s
[18.7s] frozen 81868 frozen 83122 
[98.5s] client ended after 953 pieces; last: data: [DONE]
[98.5s] noticed 80 s after the freeze
[98.5s] M1 shows: ready | None
[98.5s] M5 is back, playing again
[114.8s] load -> ready  16s
S    81857 /Applications/Pier.app/Contents/MacOS/Pier
S    81868 /Applications/Pier.app/Contents/Resources/python/bin/python3.13 -m pierd
```

## 2026-12-25 10:01 UTC · Time how long old and new settings take to notice a dead link

```text
connected over Wi-Fi
Wi-Fi Power (en0): Off 
M1 new: ["TimeoutError(60, 'Operation timed out')"] after 12.0 s
M1 old: ["TimeoutError(60, 'Operation timed out')"] after 13.9 s
Wi-Fi Power (en0): On
<ip>
ready
M5 old: ['OSError(49, "Can\'t assign requested address")'] after 13.9 s (M5 clock)
M5 new: ['OSError(49, "Can\'t assign requested address")'] after 14.0 s (M5 clock)
```

## 2026-12-25 10:51 UTC · Check both tests and the speed over time

```text
16:21:27
[ 1555s]  32.2/33.0 GB, Pier says 35 s left
[ 1576s]  32.5/33.0 GB, Pier says 35 s left
[ 1596s]  32.5/33.0 GB, Pier says 335 s left
[09:08] #43 chat     467 chars, 7 tok/s, first word 1.8 s | 0 problems, 50 min left
[09:49] #44 chat    1309 chars, 10 tok/s, first word 1.6 s | 0 problems, 50 min left
[10:28] #45 chat    1014 chars, 9 tok/s, first word 3.7 s | 0 problems, 49 min left
[10:30] #46 stop     116 chars | 0 problems, 49 min left
[03:48] M1 swap 3610.62M pierd 76 MB, M5 swap 3459.00M pierd 271 MB
min  0-5: 12 chats, tok/s mean 19 low 9 high 27, first word median 2.1 s
min  5-10: 9 chats, tok/s mean 13 low 4 high 20, first word median 1.8 s
min 10-15: 1 chats, tok/s mean 9 low 9 high 9, first word median 3.7 s
System-wide memory free percentage: 45%
1
0
43 GB free
System-wide memory free percentage: 7%
```

## 2026-12-25 10:51 UTC · Look at memory, swapping, GPU use and the link on both Macs while it's slow

```text
[M1] swap total = 4096.00M  used = 2724.69M  free = 1371.31M  (encrypted)
[M1] GB free/wired/compressor: 0.1 14.3 1.2 
[M1] MB/s decompress,compress,pagein,pageout,swapin,swapout (vm_stat order): 134 277 19 0 3 0 
[M1] Decompressions: Compressions: Pageins: Pageouts: Swapins: Swapouts: 
[M1]  10.4 166960       16:03:06 claude
[M1]   6.1  62128    18-16:50:19 /System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal
[M1]   5.6  33456 18530-16:21:22 /System/Library/PrivateFrameworks/SkyLight.framework/Resources/WindowServer
[M1]   5.5  65280          15:09 /Applications/Pier.app/Contents/MacOS/Pier
[M1]   4.0  46016       14:46:58 /Applications/Wispr Flow.app/Contents/MacOS/Wispr Flow
[M1]   3.7   3392    22-06:40:30 /System/Library/CoreServices/talagentd
[M1]   1.7  21104       14:46:53 /Applications/Wispr Flow.app/Contents/Frameworks/Wispr Flow Helper (Renderer).app/Contents/MacOS/Wispr Flow Helper (Renderer)
[M1]   1.7  13472       14:46:54 /Applications/Wispr Flow.app/Contents/Resources/swift-helper-app-dist/Wispr Flow Companion.app/Contents/MacOS/Wispr Flow
[M1] "Alloc system memory"=13893730304
[M1] "Renderer Utilization %"=51
[M1] "Device Utilization %"=88
[M1] "In use system memory"=344424448
[M1] Now drawing from 'AC Power'
[M1]  -InternalBattery-0 (id=<id>)	100%; charged; 0:00 remaining present: true
[M1]  lowpowermode         0
[M5] swap total = 3072.00M  used = 1978.62M  free = 1093.38M  (encrypted)
[M5] GB free/wired/compressor: 1.4 12.9 0.4 0.6 0.0 
[M5] MB/s decompress,compress,pagein,pageout,swapin,swapout (vm_stat order): 1 0 0 0 0 0 
[M5] Decompressions: Compressions: Pageins: Pageouts: Swapins: Swapouts: 
[M5]  23.3  86512 09-01:38:15 /System/Library/PrivateFrameworks/SkyLight.framework/Resources/WindowServer
[M5]   5.7 137312       14:01 /Applications/Pier.app/Contents/Resources/python/bin/python3.13
[M5]   3.4  42816       19:00 /Applications/Pier.app/Contents/MacOS/Pier
[M5]   0.7  47824       18:57 /Applications/Pier.app/Contents/Resources/python/bin/python3.13
[M5]   0.4  13856 09-01:38:16 /usr/libexec/logd
[M5]   0.3  24784 09-01:38:08 /Applications/BetterDisplay.app/Contents/MacOS/BetterDisplay
[M5]   0.3  57968 09-01:38:12 /System/Library/CoreServices/ControlCenter.app/Contents/MacOS/ControlCenter
[M5]   0.2   2320       00:08 sh
[M5] "Alloc system memory"=27155447808
[M5] "Renderer Utilization %"=34
[M5] "Device Utilization %"=84
[M5] "In use system memory"=25968230400
[M5] Now drawing from 'AC Power'
[M5]  -InternalBattery-0 (id=<id>)	80%; AC attached; not charging present: true
[M5]  lowpowermode         0
usb None {'id': '<id>', 'ips': ['<ip>', '<ip>'], 'port': 52500, 'ip': '<ip>', 'iface': 'en4', 'link': 'usb', 'latency_ms': 0.5, 'seen': 1798195906.7539341, 'reachable': True, 'error': None, 'paired': True}
9.170873218799903 373.95193586596235
[09:49] #44 chat    1309 chars, 10 tok/s, first word 1.6 s | 0 problems, 50 min left
[10:28] #45 chat    1014 chars, 9 tok/s, first word 3.7 s | 0 problems, 49 min left
[10:30] #46 stop     116 chars | 0 problems, 49 min left
```

## 2026-12-25 10:54 UTC · Compare speed and memory in the bloated state and after a fresh load

```text
[the end of the uncensored questions, left out]
bloated: M1 worker 11 GB, M5 worker 24 GB
API: 500 tokens, 9.7 a second
{"ok": true}{"ok": true} loaded in 15 s
fresh: M1 worker 7491 MB, M5 worker 21 GB
API: 500 tokens, 19.9 a second
API: 500 tokens, 20.7 a second
after two stories: M1 worker 7572 MB, M5 worker 22 GB
```

## 2026-12-25 10:57 UTC · Measure how fast memory grows in the current build

```text
before: M1 7.94 GB, M5 23.12 GB
after 7 requests: M1 12.30 GB, M5 25.73 GB
API: 500 tokens, 14.0 a second
```

## 2026-12-25 10:59 UTC · Run all engine tests side by side, and check that the new test fails without the fix

```text
13:import json
14:import os
15:import re
16:import secrets
17:import shutil
18:import socket
19:import sys
20:import time
21:from http.server import ThreadingHTTPServer
22:from pathlib import Path
24:import mlx.core as mx
25:from huggingface_hub import snapshot_download
26:from mlx_lm.tokenizer_utils import load as load_tokenizer
28:from ..chat import ChatHandler, Speech
29:from ..fetch import META, fetch
30:from ..runtime import Cancelled, Runtime
31:from . import DRAFTERS, FIRST_LAYERS, is_qwen4, kept_at
32:from .line import Drafter, Front, Helper, Sampler, Wire, Writer, help_out
33:from .stage import DiskTable, Grams, build, pieces, read, text_args
before: from ..chat import ChatHandler, Speech
All checks passed!
[tests.test_qwen4.Plan] Ran 3 tests in 0.000s
[tests.test_qwen4.Plan] OK
[tests.test_qwen4.Memory] Ran 1 test in 2.950s
[tests.test_qwen4.Memory] OK
[tests.test_qwen4.Dice] Ran 3 tests in 3.144s
[tests.test_qwen4.Dice] OK
[tests.test_qwen4.Layers] Ran 5 tests in 3.145s
[tests.test_qwen4.Layers] OK
[tests.test_pierd] Ran 25 tests in 4.673s
[tests.test_pierd] OK
[tests.test_qwen4.Api] Ran 3 tests in 8.264s
[tests.test_qwen4.Api] OK
[tests.test_qwen4.TwoMacs] Ran 4 tests in 40.511s
[tests.test_qwen4.TwoMacs] OK
-- with the old line.py:
FAIL: test_nothing_stays_behind (tests.test_qwen4.Memory.test_nothing_stays_behind)
AssertionError: 1194810 not less than 1000000.0
Ran 1 test in 0.157s
FAILED (failures=1)
```

## 2026-12-25 11:03 UTC · Measure memory growth and speed with the fix, and find the misleading message

```text
{"ok": true} loaded in 15 s
API: 500 tokens, 24.1 a second
before: M1 7.71 GB, M5 22.84 GB
   65s 8 requests: M1 7.88 GB, M5 23.16 GB
after 8 requests: M1 7.88 GB, M5 23.16 GB
API: 500 tokens, 24.5 a second
rank 0: answered: read 121 of 121 tokens in 1.16 s, wrote 51 at 20.3 a second, 1.5 a round, waited 38%, holds 22.75 GB, peak 24.2 GB
rank 0: answered: read 1507 of 1507 tokens in 4.74 s, wrote 69 at 20.7 a second, 1.6 a round, waited 39%, holds 22.72 GB, peak 24.2 GB
rank 0: answered: read 1133 of 1133 tokens in 4.72 s, wrote 82 at 20.6 a second, 1.5 a round, waited 39%, holds 22.76 GB, peak 24.2 GB
rank 0: answered: read 3091 of 3091 tokens in 8.68 s, wrote 118 at 21.9 a second, 1.5 a round, waited 34%, holds 22.81 GB, peak 24.3 GB
rank 0: answered: read 2717 of 2717 tokens in 7.40 s, wrote 100 at 22.3 a second, 1.6 a round, waited 28%, holds 22.86 GB, peak 24.3 GB
rank 0: answered: read 36 of 36 tokens in 0.39 s, wrote 500 at 24.4 a second, 1.5 a round, waited 33%, holds 22.75 GB, peak 24.3 GB
104-        """Serve this model the best way these Macs can. `spread`: across Macs even if one would do."""
105-        def find():
106-            return next((m for m in self.models() if m["repo"] == repo), None)
107-        found = find()
108-        if not found:                        # it may be on a paired Mac that hasn't told us yet
109-            for p in self.partners():
110-                self._ask_models(p)
111-            found = find()
112-        if not found:
113-            raise LookupError(f"{repo} isn't downloaded")
114-        before, self.asked = self.asked, found.get("on_id")
115-        if before and before != self.asked:  # this replaces what this Mac had started over there
116-            if peer := next((p for p in self.partners() if p["id"] == before), None):
117-                self.ask(peer, "stop", 20)
118-                self.discovery.refresh(peer)
119-        if self.asked:                       # the Mac that has it takes over from here
120-            peer = next(p for p in self.partners() if p["id"] == self.asked)
121-            self.cluster.stop()
122-            self.runtime.unload()
123-            self.ask(peer, "serve", repo=repo, spread=spread)
124-            self.discovery.refresh(peer)
125-        elif found["qwen4"]:
126-            self._free_memory()
127-            self.cluster.start_qwen4(repo, found["qwen4"], self.partners(), spread)
128-        elif spread or found["fit"] == "too_big" and found["splittable"] and self.partners():
129-            self._free_memory()
130-            self.cluster.start(repo, self.partners())
131-        elif found["fit"] == "too_big":
132:            raise ValueError("Too big for this Mac's memory")
133-        else:
134-            self.cluster.stop()
135-            self.runtime.load(repo)
136-
```

## 2026-12-25 11:41 UTC · Collect the numbers from both hour tests

```text
soak-first.log | total 49 {'chat': 24, 'think': 4, 'stop': 4, 'two': 6, 'sum': 6, 'needle': 5} | problems 0 | [11:22] #49 chat     640 chars, 12 tok/s, first word 3.6 s | 0 problems, 48 min left
  chat tok/s per 2 min: {0: 20.1, 2: 15.3, 4: 18.2, 6: 15.3, 8: 8.2, 10: 10.5}
  chat all: median 17 low 4 high 27
  first word median: {'chat': 2.3, 'think': 0.5, 'sum': 0.5, 'needle': 33.5}
soak.log | total 196 {'chat': 99, 'think': 16, 'stop': 20, 'two': 21, 'sum': 19, 'needle': 21} | problems 0 | [32:26] #196 two        5 chars | 0 problems, 27 min left
  chat tok/s per 2 min: {0: 30.3, 2: 24.9, 4: 21.4, 6: 24.0, 8: 22.2, 10: 20.6, 12: 27.5, 14: 25.8, 18: 24.2, 20: 25.7, 22: 20.8, 24: 22.9, 26: 25.5, 28: 24.8, 30: 21.2, 32: 24.5}
  chat all: median 24 low 18 high 50
  first word median: {'chat': 1.4, 'think': 0.5, 'sum': 0.5, 'needle': 30.1}
[02:16] M1 model/engine/app GB, swap: 7.98 0.10 0.05 1904.06M | M5 model/engine/app GB, swap: 23.08 0.09 0.05 1602.50M
[07:19] M1 model/engine/app GB, swap: 7.85 0.11 0.05 1896.06M | M5 model/engine/app GB, swap: 23.13 0.10 0.05 1522.50M
[11:26] M1 model/engine/app GB, swap: 7.87 0.11 0.05 1888.06M | M5 model/engine/app GB, swap: 23.16 0.10 0.05 1522.50M
[18:36] M1 model/engine/app GB, swap: 7.86 0.11 0.05 1800.06M | M5 model/engine/app GB, swap: 23.18 0.10 0.05 1514.50M
[24:13] M1 model/engine/app GB, swap: 7.87 0.11 0.05 1800.06M | M5 model/engine/app GB, swap: 23.19 0.10 0.05 1514.50M
[28:01] M1 model/engine/app GB, swap: 7.85 0.11 0.05 1800.06M | M5 model/engine/app GB, swap: 23.04 0.11 0.05 1514.50M
[30:57] M1 model/engine/app GB, swap: 7.87 0.11 0.05 1800.06M | M5 model/engine/app GB, swap: 23.17 0.11 0.05 1506.50M
17:11:26
```
