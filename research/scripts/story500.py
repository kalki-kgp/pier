import json,time,urllib.request
b={"messages":[{"role":"user","content":"Write a 600 word story about a lighthouse."}],"stream":True,"temperature":0,"max_tokens":500,"chat_template_kwargs":{"enable_thinking":False}}
t=time.time(); first=None; u=None
for l in urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:52500/v1/chat/completions",json.dumps(b).encode(),{"Content-Type":"application/json"}),timeout=100):
    if l.startswith(b"data: {"):
        d=json.loads(l[6:]); u=d.get("usage") or u
        if first is None and d["choices"] and d["choices"][0]["delta"].get("content"): first=time.time()
n=u["completion_tokens"]; print(f"API: {n} tokens, {n/(time.time()-first):.1f} a second")
