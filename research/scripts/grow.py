"""About a minute of requests of many different sizes; how much memory each Mac's part of Pier holds before and after."""
import json,random,re,subprocess,time,urllib.request
S="SCRATCH"; random.seed(3); LINE="The harbour kept its own ledger of weather, tides and visiting ships, and every keeper added a line. "
def one(sh):
    out=subprocess.run(sh,capture_output=True,text=True).stdout; m=re.search(r"phys_footprint: (\d+) (\w+)",out); return int(m[1])/(1000 if m[2]=="MB" else 1) if m else None
F="footprint -f bytes $(pgrep -f 'Pier.app.*pierd.qwen4.worker')"
def held():
    v=[]
    for sh in (["sh","-c",F],[S+"/m5.sh",F]):
        m=re.search(r"phys_footprint: (\d+) B",subprocess.run(sh,capture_output=True,text=True).stdout); v.append(int(m[1])/1e9 if m else 0)
    return "M1 %.2f GB, M5 %.2f GB"%tuple(v)
def ask(p,n):
    r=json.load(urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:52500/v1/chat/completions",json.dumps({"messages":[{"role":"user","content":p}],"max_tokens":n,"temperature":0,"chat_template_kwargs":{"enable_thinking":False}}).encode(),{"Content-Type":"application/json"}),timeout=200)); return r["usage"]
print("before:",held(),flush=True); t0=time.time(); k=0
while time.time()-t0<60:
    k+=1; ask(LINE*random.randint(1,150)+f"\nWrite {k} short sentences about the sea.",random.randint(10,150))
    if k%8==0: print(f"  {time.time()-t0:3.0f}s {k} requests: {held()}",flush=True)
print(f"after {k} requests:",held())
