import socket,subprocess,sys,threading,time
S="SCRATCH"; sys.path.insert(0,"~/Developer/pier-two-mac/engine")
from pierd import net
src=open(S+"/echo5.py").read(); ns={}; exec(src[src.index("def opts"):src.index("def run")],{"socket":socket},ns); opts=ns["opts"]
far=subprocess.Popen([S+"/m5.sh","python3 -u - "],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True); far.stdin.write(src); far.stdin.close(); time.sleep(2)
socks={}
for n in("old","new"):
    s=net.connect("<ip>",52777,"en0",5); s.sendall(n.encode()); opts(s,n=="new"); s.settimeout(None); socks[n]=s; time.sleep(.5)
print("connected over Wi-Fi",flush=True); time.sleep(1)
r=subprocess.run([S+"/m5.sh","(sleep 40; networksetup -setairportpower en0 on) >/dev/null 2>&1 </dev/null & networksetup -setairportpower en0 off; networksetup -getairportpower en0"],capture_output=True,text=True); off=time.time(); print(r.stdout.strip(),r.stderr.strip()[:100],flush=True)
def run(n,s):
    ends=[]
    def rd():
        try:
            while s.recv(4096): pass
            ends.append("closed")
        except OSError as e: ends.append(repr(e))
    threading.Thread(target=rd,daemon=True).start()
    while time.time()-off<37 and not ends:
        try: s.send(b"x"*200)
        except OSError as e: ends.append(repr(e)); break
        time.sleep(.02)
    print(f"M1 {n}: {ends or 'still waiting'} after {time.time()-off:.1f} s",flush=True)
ts=[threading.Thread(target=run,args=x) for x in socks.items()]
[t.start() for t in ts]; [t.join() for t in ts]
for s in socks.values(): s.close()
time.sleep(max(0,46-(time.time()-off)))
print(subprocess.run([S+"/m5.sh","networksetup -getairportpower en0; ipconfig getifaddr en0"],capture_output=True,text=True).stdout.strip(),flush=True)
try: out=far.communicate(timeout=25)[0]
except subprocess.TimeoutExpired: far.kill(); out=far.communicate()[0]
for l in out.splitlines(): print(l if " at " not in l else l.rsplit(" at ",1)[0]+f" after {float(l.rsplit(' at ',1)[1])-off:.1f} s (M5 clock)")
