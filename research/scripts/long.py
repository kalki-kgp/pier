"""One long answer (about 900 words) and one long prompt, through Pier's API; speed per 200 tokens shows heat."""
import http.client, json, sys, time
from pathlib import Path
def ask(content, n):
    c = http.client.HTTPConnection("127.0.0.1", 52500, timeout=300); t0 = time.time(); ts = []; use = {}; text = ""
    c.request("POST", "/v1/chat/completions", json.dumps({"messages": [{"role": "user", "content": content}], "stream": True, "max_tokens": n, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}}), {"Content-Type": "application/json"})
    for line in c.getresponse():
        if not line.startswith(b"data: {"): continue
        o = json.loads(line[6:])
        if "error" in o: print(o); return
        use = o.get("usage") or use; d = o["choices"][0]["delta"].get("content")
        if d: ts.append((time.time() - t0, len(text))); text += d
    return use, ts, text
use, ts, text = ask("Write a detailed guide to growing tomatoes on a balcony: containers, soil, watering, feeding, pests, harvest. About 900 words.", 1300)
n = use["completion_tokens"]; per = len(text) / n; row = []
for a in range(0, n, 250):
    seg = [t for t, l in ts if a * per <= l < (a + 250) * per]
    if len(seg) > 5: row.append(f"{(min(a + 250, n) - a) / (seg[-1] - seg[0]):.0f}")
print(f"long answer: {n} tokens at {(n-1)/(ts[-1][0]-ts[0][0]):.1f} a second; per 250 tokens: {' '.join(row)}", flush=True)
src = Path("engine/pierd/server.py").read_text()[:16000]
use, ts, text = ask(src + "\n\nIn one sentence: what does this file do?", 80)
print(f"long prompt: {use['prompt_tokens']} tokens, first word after {ts[0][0]:.1f} s ({use['prompt_tokens']/ts[0][0]:.0f} a second) | {text[:160]!r}")
