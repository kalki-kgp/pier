# Downloads a big model to the M5 through Pier, printing progress every 20 s.
import json,sys,time,urllib.request
U="http://127.0.0.1:52500"; repo=sys.argv[1]; t0=time.time(); last=0; gone=0
def st(): return json.load(urllib.request.urlopen(U+"/pier/status",timeout=15))
mac=st()["peers"][0]["id"]
print(urllib.request.urlopen(urllib.request.Request(U+"/pier/models/download",json.dumps({"repo":repo,"mac":mac}).encode(),{"Content-Type":"application/json"}),timeout=30).read().decode(),flush=True)
while True:
    try: d=[x for x in st()["downloads"] if x["repo"]==repo]
    except Exception as e: print(f"[{time.time()-t0:5.0f}s] Pier on the M1 not answering: {e!r}",flush=True); time.sleep(10); continue
    if not d:
        gone+=1
        if gone>30: print(f"[{time.time()-t0:5.0f}s] no longer listed, so finished or stopped",flush=True); break
    else:
        gone=0; x=d[0]
        if x["state"] in("failed","done"): print(f"[{time.time()-t0:5.0f}s] {x['state']} {x['error'] or ''}",flush=True); break
        if time.time()-last>20: last=time.time(); print(f"[{time.time()-t0:5.0f}s] {x['done']/1e9:5.1f}/{(x['total'] or 0)/1e9:.1f} GB, Pier says {x['seconds_left']} s left",flush=True)
    time.sleep(2)
