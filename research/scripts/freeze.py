import http.client, json, subprocess, threading, time, urllib.request
S="SCRATCH"; U="http://127.0.0.1:52500"
t0=time.time(); say=lambda *a: print(f"[{time.time()-t0:4.1f}s]",*a,flush=True)
def st(): return json.load(urllib.request.urlopen(U+"/pier/status",timeout=10))
def load():
    t=time.time(); urllib.request.urlopen(urllib.request.Request(U+"/pier/load",json.dumps({"repo":"AtomicChat/Qwen4-35B-A3B-Uncensored-MLX-AD-6bit","split":True}).encode(),{"Content-Type":"application/json"}),timeout=60)
    while time.time()-t<50:
        r=st()["runtime"]
        if r["state"] in("ready","failed","error"): break
        time.sleep(.5)
    say("load ->",r["state"],r.get("error") or "",f"{time.time()-t:.0f}s"); return r["state"]=="ready"
def client():
    c=http.client.HTTPConnection("127.0.0.1",52500,timeout=60); c.request("POST","/v1/chat/completions",json.dumps({"messages":[{"role":"user","content":"Write a long story about a lighthouse."}],"stream":True,"max_tokens":1500}),{"Content-Type":"application/json"})
    n,end,last=0,b"",time.time()
    try:
        for l in c.getresponse():
            if l.startswith(b"data:"): n+=1; end=l; last=time.time()
    except Exception as e: say("client exception",repr(e))
    say(f"client ended after {n} pieces; last:",end.decode().strip()[:200])
if load():
    th=threading.Thread(target=client); th.start(); time.sleep(4)
    r=subprocess.run([S+"/m5.sh",'for p in $(pgrep -f "/Applications/Pier.app/Contents/Resources/python"); do kill -STOP $p && echo frozen $p; done; (sleep 25; for p in $(pgrep -f "/Applications/Pier.app/Contents/Resources/python"); do kill -CONT $p; done) >/dev/null 2>&1 </dev/null &'],capture_output=True,text=True); say(r.stdout.strip().replace("\n"," "),r.stderr[:100]); cut=time.time()
    th.join(); say(f"noticed {time.time()-cut:.0f} s after the freeze"); r=st(); say("M1 shows:",r["runtime"]["state"],"|",r["runtime"]["error"])
    time.sleep(max(0,28-(time.time()-cut))); say("M5 is back, playing again"); 
    for _ in range(3):
        try:
            if load(): break
        except Exception as e: say("not yet:",getattr(e,"read",lambda:repr(e).encode())().decode()[:160])
        time.sleep(3)
    urllib.request.urlopen(urllib.request.Request(U+"/pier/unload",b"{}",{"Content-Type":"application/json"}),timeout=30)
