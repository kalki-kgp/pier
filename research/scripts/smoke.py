import json,sys,time,urllib.request
U="http://127.0.0.1:52500"
def st(): return json.load(urllib.request.urlopen(U+"/pier/status",timeout=10))["runtime"]
def post(p,**b): return urllib.request.urlopen(urllib.request.Request(U+p,json.dumps(b).encode(),{"Content-Type":"application/json"}),timeout=60)
repo,split=sys.argv[1],len(sys.argv)>2; t=time.time()
try: post("/pier/load",repo=repo,**({"split":True} if split else {}))
except urllib.error.HTTPError as e: print("refused:",e.read().decode()[:250]); sys.exit()
while time.time()-t<45:
    r=st()
    if r["state"] in("ready","failed","error") or (r["state"]=="idle" and time.time()-t>5): break
    time.sleep(1)
print(repo.split("/")[1],"->",r["state"],r.get("error") or "",f"{time.time()-t:.0f}s",flush=True)
if r["state"]=="ready":
    d=json.load(post("/v1/chat/completions",messages=[{"role":"user","content":"Name three planets."}],max_tokens=40,chat_template_kwargs={"enable_thinking":False})); print("answer:",d["choices"][0]["message"]["content"][:80].replace("\n"," "))
post("/pier/unload"); time.sleep(2)
