"""A local proxy that can be cut, between a second engine and Hugging Face: does a download survive no internet, and a restart?"""
import json, os, select, shutil, signal, socket, subprocess, threading, time, urllib.request
S="SCRATCH"; E="~/Developer/pier-two-mac/engine"; HUB=S+"/cuthub"; REPO="mlx-community/Qwen3-0.6B-4bit"; U="http://127.0.0.1:52600"
cut=False; live=set(); t0=time.time()
def say(*a): print(f"[{time.time()-t0:5.1f}s]",*a,flush=True)
def pipe(c):
    try:
        head=b""
        while b"\r\n\r\n" not in head: 
            d=c.recv(4096)
            if not d: return c.close()
            head+=d
        host,port=head.split()[1].decode().split(":")
        if cut: return c.close()
        r=socket.create_connection((host,int(port)),timeout=10); live.update((c,r)); c.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
        while True:
            for s in select.select([c,r],[],[],60)[0]:
                d=s.recv(65536)
                if not d: raise OSError
                (r if s is c else c).sendall(d)
    except (OSError,ValueError): pass
    finally:
        for s in (c,): s.close()
        try: r.close()
        except Exception: pass
def serve():
    l=socket.create_server(("127.0.0.1",8898)); 
    while True: threading.Thread(target=pipe,args=(l.accept()[0],),daemon=True).start()
threading.Thread(target=serve,daemon=True).start()
env={**os.environ,"HTTPS_PROXY":"http://127.0.0.1:8898","https_proxy":"http://127.0.0.1:8898","NO_PROXY":"127.0.0.1,localhost","HF_HUB_CACHE":HUB,"PIER_PORT":"52600","PIER_NODE_ID":"cuttest00000","PIER_NO_BONJOUR":"1"}
def start():
    p=subprocess.Popen([E+"/.venv/bin/python","-m","pierd"],cwd=E,env=env,stdout=open(S+"/cut-engine.log","a"),stderr=subprocess.STDOUT)
    for _ in range(60):
        try: urllib.request.urlopen(U+"/pier/status",timeout=2); return p
        except OSError: time.sleep(.25)
def dl():
    d=json.load(urllib.request.urlopen(U+"/pier/status",timeout=5))["downloads"]; return d[0] if d else None
def show(d): return "gone" if not d else f"{d['state']} {d['done']/1e6:.0f}/{(d['total'] or 0)/1e6:.0f} MB, left {d['seconds_left']}, says {d['error']!r}"
import atexit; p=start(); atexit.register(lambda: p.kill()); say("engine up")
urllib.request.urlopen(urllib.request.Request(U+"/pier/models/download",json.dumps({"repo":REPO}).encode(),{"Content-Type":"application/json"}),timeout=10)
did_cut=did_restart=False; last=0
while time.time()-t0<100:
    d=dl()
    if time.time()-last>3: say(show(d)); last=time.time()
    if not d: say("finished"); break
    if d["state"]=="failed": break
    if d["total"] and not did_cut and d["done"]>.2*d["total"]:
        did_cut=cut=True; say("CUT at",show(d)); [s.close() for s in list(live)]; c0=time.time()
    if cut and time.time()-c0>15: cut=False; say("back; it said",show(d))
    if did_cut and not cut and not did_restart and d["error"] is None and d["done"]>.4*d["total"]:
        did_restart=True; say("QUIT at",show(d)); p.terminate(); p.wait(10); time.sleep(1.5); say("hidden downloads left:",subprocess.run("pgrep -f 'pierd.download.*Qwen3-0.6B'",shell=True,capture_output=True,text=True).stdout.split()); p=start(); say("restarted:",show(dl()))
    time.sleep(.3)
say("files:",sorted(os.listdir(HUB)) if os.path.isdir(HUB) else None, "leftover halves:",subprocess.run(["find",HUB,"-name","*.incomplete"],capture_output=True,text=True).stdout.split())
p.terminate()
