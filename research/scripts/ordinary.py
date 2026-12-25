"""An ordinary model on this Mac's own engine: requests of many sizes, each answer checked, memory measured. Runs on the Mac it tests."""
import json,random,re,subprocess,sys,time,urllib.request
port,repo,secs,pat,split=int(sys.argv[1]),sys.argv[2],int(sys.argv[3]),sys.argv[4],len(sys.argv)>5; U=f"http://127.0.0.1:{port}"; random.seed(5)
LINE="The harbour kept its own ledger of weather, tides and visiting ships, and every keeper added a line. "
def post(p,b,t=200): return json.load(urllib.request.urlopen(urllib.request.Request(U+p,json.dumps(b).encode(),{"Content-Type":"application/json"}),timeout=t))
def st(): return json.load(urllib.request.urlopen(U+"/pier/status",timeout=10))["runtime"]
def held():
    p=subprocess.run(["pgrep","-f",pat],capture_output=True,text=True).stdout.split(); t=0
    for x in p:
        m=re.search(r"phys_footprint: (\d+) B",subprocess.run(["footprint","-f","bytes",x],capture_output=True,text=True).stdout); t+=int(m[1]) if m else 0
    return t/1e9
post("/pier/cluster/start" if split else "/pier/load",{"repo":repo}); t0=time.time()
while st()["state"]!="ready":
    if time.time()-t0>90: print("NOT READY",st()); sys.exit(1)
    time.sleep(.5)
print(f"{repo}{' split' if split else ''}: ready in {time.time()-t0:.0f} s",flush=True)
post("/v1/chat/completions",{"messages":[{"role":"user","content":"Say hi."}],"max_tokens":10}); print(f"[  0s] start: holds {held():.2f} GB",flush=True)
t0=time.time(); n=ok=0; peak=0; sp=[]; last=t0
while time.time()-t0<secs:
    n+=1; code=random.randint(1000,9999); k=random.randint(1,220)
    r=post("/v1/chat/completions",{"messages":[{"role":"user","content":LINE*(k//2)+f"The secret number is {code}. "+LINE*(k-k//2)+"\n\nFirst say the secret number, then write some sentences about the sea."}],"temperature":0,"max_tokens":random.choice([40,120,250]),"chat_template_kwargs":{"enable_thinking":False}})
    ok+=str(code) in r["choices"][0]["message"]["content"].replace(",",""); sp.append(st()["last_tps"] or 0)
    if time.time()-last>12: last=time.time(); h=held(); peak=max(peak,h); print(f"[{time.time()-t0:3.0f}s] {n} requests, {ok} right, holds {h:.2f} GB, {sp[-1]:.0f} tok/s",flush=True)
q=max(1,len(sp)//4); print(f"DONE {n} requests, {ok} found the number, holds {held():.2f} GB (most seen {peak:.2f}), speed first quarter {sum(sp[:q])/q:.0f}, last quarter {sum(sp[-q:])/q:.0f} tok/s")
