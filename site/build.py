"""Writes the recorded answer (demo.json) into public/index.html, word by word with its real times."""
import html, json, re
from pathlib import Path
here = Path(__file__).parent
d = json.loads((here / "demo.json").read_text())
pieces = "".join(f'<span data-t="{t}">{html.escape(x)}</span>' for t, x in d["pieces"])
p = here / "public/index.html"
s = p.read_text()
s = re.sub(r"(<!--answer-->).*?(<!--/answer-->)", lambda m: m[1] + pieces + m[2], s, flags=re.S)
n = 10, 30
bars = [''.join(f'<i style="--i:{i / k:.3f}"></i>' for i in range(k)) for k in n]
for name, b in zip(("m1", "m5"), bars):
    s = re.sub(rf"(<!--{name}-->).*?(<!--/{name}-->)", lambda m: m[1] + b + m[2], s, flags=re.S)
p.write_text(s)
