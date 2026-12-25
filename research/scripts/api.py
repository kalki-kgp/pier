"""Speed through Pier's normal API on this Mac.  api.py [speed|talk|think|stop]..."""
import http.client, json, sys, time
PROMPTS = {"code": "Write a Python function that parses an ISO 8601 duration like P3DT4H5M into seconds, with error handling and three tests.",
           "maths": "A train leaves at 09:10 at 72 km/h. A second train leaves the same station at 09:40 at 96 km/h on the same track direction. When and how far away does it catch up? Show each step.",
           "chat": "My friend keeps cancelling plans at the last minute. How do I bring it up without starting a fight?"}
def ask(messages, think=False, **kw):
    c = http.client.HTTPConnection("127.0.0.1", 52500, timeout=300); t0 = time.time()
    c.request("POST", "/v1/chat/completions", json.dumps({"messages": messages, "stream": True, "chat_template_kwargs": {"enable_thinking": think}, **kw}), {"Content-Type": "application/json"})
    r, text, mind, first, last, use, why = c.getresponse(), "", "", None, None, None, None
    if r.status != 200: print(r.status, r.read()[:300]); sys.exit(1)
    for line in r:
        if not line.startswith(b"data: {"): continue
        o = json.loads(line[6:])
        if "error" in o: print("ERROR", o); break
        d = o["choices"][0]["delta"]; why = o["choices"][0]["finish_reason"] or why; use = o.get("usage") or use
        if d.get("content") or d.get("reasoning"):
            last = time.time(); first = first or last; text += d.get("content") or ""; mind += d.get("reasoning") or ""
    n = use["completion_tokens"] if use else 0
    return dict(text=text, mind=mind, tps=(n - 1) / max((last or 1) - (first or 0), 1e-6), n=n, wait=(first or t0) - t0, prompt=use and use["prompt_tokens"], why=why)
for what in sys.argv[1:] or ["speed"]:
    if what == "speed":
        ask([{"role": "user", "content": "Hi"}], max_tokens=20); all_ = []
        for name, p in PROMPTS.items():
            a = ask([{"role": "user", "content": p}], temperature=0, max_tokens=120); all_.append(a["tps"])
            print(f"{name:5s} {a['tps']:5.1f} tokens/s, first word after {a['wait']:.2f} s, {a['n']} tokens, ended: {a['why']} | {a['text'][:70]!r}", flush=True)
        print(f"average {sum(all_)/3:.1f} tokens/s", flush=True)
    if what == "talk":
        m = [{"role": "system", "content": "You are a helpful assistant. Keep answers under 80 words."}]
        for q in ("My cat is called Biscuit and she weighs 4.2 kg. Say hi to her.", "The vet said 5% of her weight in food per day. How many grams is that?", "What's my cat's name, and what did I tell you about her weight?"):
            m.append({"role": "user", "content": q}); a = ask(m); m.append({"role": "assistant", "content": a["text"]})
            print(f"{a['tps']:5.1f} tokens/s, first word after {a['wait']:.2f} s, prompt {a['prompt']} | {a['text'][:200]!r}", flush=True)
    if what == "think":
        a = ask([{"role": "user", "content": "What is 17 * 23? Answer with just the number."}], think=True, max_tokens=600)
        print(f"thinking {len(a['mind'])} characters: {a['mind'][:90]!r} | answer {a['text']!r} | {a['tps']:.1f} tokens/s, ended: {a['why']}", flush=True)
    if what == "stop":
        a = ask([{"role": "user", "content": "Count from 1 to 20, separated by commas and spaces."}], temperature=0, stop=["12"]); print("stop at 12:", repr(a["text"]), a["why"])
        b = [ask([{"role": "user", "content": "Invent a name for a coffee shop on the moon. One line."}], seed=s, temperature=1.0)["text"] for s in (5, 5, 6)]; print("seeds 5, 5, 6:", b, "same" if b[0] == b[1] else "DIFFERENT")
