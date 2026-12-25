# How much can a model really take on this Mac? Fill GPU memory 1 GB at a time with random data,
# re-reading all of it each step like a model does. Stops at the first sign of strain; frees everything.
import re, subprocess, time
import mlx.core as mx
def sh(*c): return subprocess.run(c, capture_output=True, text=True).stdout
def swap(): return float(re.search(r"used = ([\d.]+)M", sh("sysctl", "-n", "vm.swapusage")).group(1)) / 1000
def level(): return int(sh("sysctl", "-n", "kern.memorystatus_vm_pressure_level"))
cap = mx.device_info()["max_recommended_working_set_size"] / 1e9
s0, held, t0 = swap(), [], time.time()
print(f"Metal limit {cap:.1f} GB, swap at start {s0:.2f} GB", flush=True)
for gb in range(1, int(cap) + 1):
    a = mx.random.randint(0, 2**31 - 1, (250_000_000,), dtype=mx.uint32); mx.eval(a); held.append(a)
    t = time.time(); mx.eval([mx.sum(x) for x in held]); dt = time.time() - t
    grew, lv = swap() - s0, level()
    print(f"{gb}/{int(cap)} GB held | reads {gb/dt:5.1f} GB/s | swap {grew:+.2f} GB | pressure {['?','normal','warning','?','critical'][lv]} | {time.time()-t0:.0f}s", flush=True)
    if lv >= 4 or grew > 2 or (gb > 3 and gb / dt < 15): print("stopping here", flush=True); break
    time.sleep(.5)
