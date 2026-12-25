"""An hour of chatting with the 6-bit across both Macs. Every answer is checked; one line per request."""
import json, random, re, subprocess, sys, threading, time, urllib.request
S="SCRATCH"; U="http://127.0.0.1:52500"; HOURS=float(sys.argv[1]); random.seed(7)
t0=time.time(); end=t0+HOURS*3600; bad=[]; speeds=[]; n=0
def el(): s=int(time.time()-t0); return f"{s//60:02d}:{s%60:02d}"
def get(): return json.load(urllib.request.urlopen(U+"/pier/status",timeout=15))
def ask(msgs, think=False, cap=600, stop_after=None):
    b={"messages":msgs,"stream":True,"max_tokens":cap,"chat_template_kwargs":{"enable_thinking":think}}; t=time.time(); text=why=""; first=None; use=None; k=0; err=None
    r=urllib.request.urlopen(urllib.request.Request(U+"/v1/chat/completions",json.dumps(b).encode(),{"Content-Type":"application/json"}),timeout=180)
    for l in r:
        if not l.startswith(b"data: {"): continue
        d=json.loads(l[6:])
        if "error" in d: err=d["error"]["message"]; break
        use=d.get("usage") or use
        for c in d["choices"]:
            if c["delta"].get("content") or c["delta"].get("reasoning"): first=first or time.time(); k+=1
            text+=c["delta"].get("content") or ""; why=c.get("finish_reason") or why
        if stop_after and k>=stop_after: r.close(); return text,"stopped",None,None,None
    n_=(use or {}).get("completion_tokens",0); return text,why,err,(n_/(time.time()-first) if first and n_>20 else None),(first or time.time())-t
def mem():
    sh="""for w in 'python3.13 -m pierd.qwen4.worker' 'python3.13 -m pierd$' 'MacOS/Pier$'; do p=$(pgrep -f "Pier.app/.*$w" | head -1); footprint -f bytes $p 2>/dev/null | awk '/phys_footprint:/ {printf "%.2f ", $2/1e9}'; done; sysctl -n vm.swapusage | awk '{print $6}'"""
    out=[]
    for name,cmd in (("M1",["sh","-c",sh]),("M5",[S+"/m5.sh",sh])): out.append(name+" model/engine/app GB, swap: "+subprocess.run(cmd,capture_output=True,text=True).stdout.strip())
    return " | ".join(out)
LONG="The harbour kept its own ledger of weather, tides and visiting ships, and every keeper added a line. "
def loops(t):  # the same 40 characters over and over
    return len(t)>400 and t.count(t[-60:-20])>6
chat=[]; topics=["a lighthouse keeper","a recipe for dal","how TCP works","a bug in a Python loop","the French Revolution","planning a trip to Hampi","why the sky is blue"]
def one(kind):
    global chat
    if kind=="sum":
        a,b=random.randint(100,999),random.randint(100,999); t,w,e,s,f=ask([{"role":"user","content":f"What is {a} + {b}? Reply with only the number."}],cap=30); return t,e or (None if str(a+b) in t.replace(",","") else f"wrong: {a}+{b} gave {t[:40]!r}"),s,f
    if kind=="think":
        a,b=random.randint(12,60),random.randint(12,60); t,w,e,s,f=ask([{"role":"user","content":f"A box holds {a} rows of {b} apples. How many apples? End with only the number."}],think=True,cap=2500); return t,e or (None if str(a*b) in t.replace(",","") else f"wrong: {a}x{b} gave {t[-60:]!r}"),s,f
    if kind=="needle":
        c=random.randint(1000,9999); k=random.randint(60,700); p=LONG*(k//2)+f"The secret number is {c}. "+LONG*(k-k//2); t,w,e,s,f=ask([{"role":"user","content":p+"\n\nWhat is the secret number? Reply with only the number."}],cap=30); return t,e or (None if str(c) in t else f"missed {c} in {k} lines: {t[:40]!r}"),s,f
    if kind=="stop":
        t,w,e,s,f=ask([{"role":"user","content":"Write a very long story."}],stop_after=random.randint(1,60)); return t,e,s,f
    if kind=="two":
        out=[]; th=[threading.Thread(target=lambda q=q: out.append(ask([{"role":"user","content":q}],cap=40))) for q in("What is 17 + 25? Only the number.","What is 90 - 31? Only the number.")]; [x.start() for x in th]; [x.join() for x in th]
        j=" ".join(o[0] for o in out); return j,next((o[2] for o in out if o[2]),None) or (None if "42" in j and "59" in j else f"two at once gave {j!r}"),None,None
    if len(chat)>12: chat=[]
    chat.append({"role":"user","content":f"Tell me about {random.choice(topics)}." if not chat else random.choice(["Go on.","Explain that more simply.","Give an example.","Put that in a table.","What did you leave out?"])})
    t,w,e,s,f=ask(chat,cap=random.choice([200,500,900])); chat.append({"role":"assistant","content":t or "-"})
    return t,e or ("empty" if not t.strip() else "stuck in a loop" if loops(t) else None),s,f
def ready(why):
    for i in range(120):
        r=get()["runtime"]
        if r["state"]=="ready" and "6bit" in (r["repo"] or ""): return
        if r["state"] in ("idle","failed","error") and i%20==0: print(f"[{el()}] {why}: {r['state']} {r.get('error')}, loading",flush=True); urllib.request.urlopen(urllib.request.Request(U+"/pier/load",json.dumps({"repo":"AtomicChat/Qwen4-35B-A3B-Uncensored-MLX-AD-6bit"}).encode(),{"Content-Type":"application/json"}),timeout=60)
        time.sleep(1)
ready("start"); t0=time.time(); end=t0+HOURS*3600; firsts=[]
while time.time()<end:
    n+=1; kind=random.choices(["chat","sum","think","needle","stop","two"],[50,12,8,12,10,8])[0]
    try: t,problem,s,f=one(kind)
    except Exception as e: t,problem,s,f="",repr(e)[:200],None,None
    if s and kind=="chat": speeds.append((time.time()-t0,s))
    if f and kind=="chat": firsts.append(f)
    if problem: bad.append((el(),kind,problem))
    left=int(end-time.time()); print(f"[{el()}] #{n} {kind:6} {len(t):5} chars"+(f", {s:.0f} tok/s" if s else "")+(f", first word {f:.1f} s" if f else "")+(f"  PROBLEM {problem}" if problem else "")+f" | {len(bad)} problems, {max(left,0)//60} min left",flush=True)
    if n%(5 if HOURS<.1 else 25)==0:
        try: print(f"[{el()}] {mem()}",flush=True)
        except Exception as e: print("mem?",e,flush=True)
        st=get()["runtime"]["state"]
        if st!="ready": bad.append((el(),"model",st)); ready("stopped")
q=lambda a,b:[s for x,s in speeds if a<=x<b]; h=HOURS*3600; avg=lambda v: f"{sum(v)/len(v):.0f}" if v else "-"
firsts.sort(); print(f"first word in chats: middle {firsts[len(firsts)//2]:.1f} s, slowest {firsts[-1]:.1f} s") if firsts else None
print(f"DONE {n} requests, {len(bad)} problems. Chat speed first/middle/last third: {avg(q(0,h/3))}/{avg(q(h/3,2*h/3))}/{avg(q(2*h/3,h*2))} tok/s. {mem()}")
for b in bad: print("  ",*b)
