"""Kill this Mac's worker in the middle of an answer and show what a client and both Macs see."""
import http.client, json, os, signal, subprocess, threading, time, urllib.request
t0 = time.time(); say = lambda *a: print(f"[{time.time()-t0:4.1f}s]", *a, flush=True)
def status(): return json.load(urllib.request.urlopen("http://127.0.0.1:52500/pier/status", timeout=10))
def client():
    c = http.client.HTTPConnection("127.0.0.1", 52500, timeout=60)
    c.request("POST", "/v1/chat/completions", json.dumps({"messages": [{"role": "user", "content": "Write a long story about a lighthouse."}], "stream": True, "max_tokens": 1500}), {"Content-Type": "application/json"})
    n, end = 0, None
    try:
        for line in c.getresponse():
            if line.startswith(b"data:"): n += 1; end = line
    except Exception as e: say("client got an exception:", repr(e))
    say(f"client: {n} chunks, the last one:", (end or b"").decode().strip()[:220])
th = threading.Thread(target=client); th.start(); time.sleep(4)
pids = [int(p) for p in subprocess.run(["pgrep", "-f", "pierd.qwen4.worker"], capture_output=True, text=True).stdout.split()]
for p in pids: say("killing", p, subprocess.run(["ps", "-o", "command=", "-p", str(p)], capture_output=True, text=True).stdout.strip()[:120]); os.kill(p, signal.SIGKILL)
th.join(); time.sleep(2); s = status()
say("M1 shows:", s["runtime"]["state"], "|", s["runtime"]["error"], "| on", s["server"]["on"], "| last speed", s["runtime"]["last_tps"])
for p in s["peers"]: say("other Mac:", p["info"].get("model_state"), "|", (p["info"].get("serving") or {}).get("error"), "| role", p["info"].get("role"))
