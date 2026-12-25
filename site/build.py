"""Writes the measured data into the page: the recorded answer (demo.json) as words with their real
times, and every request of the two long tests (research/data/app) as public/data.js."""
import html, json, re
from pathlib import Path
here = Path(__file__).parent
logs = here.parent / "research/data/app"

pieces = json.loads((here / "demo.json").read_text())["pieces"]
page = here / "public/index.html"
words = "".join(f'<span data-t="{t}">{html.escape(x)}</span>' for t, x in pieces)
page.write_text(re.sub(r"(<!--answer-->).*?(<!--/answer-->)", lambda m: m[1] + words + m[2], page.read_text(), flags=re.S))


def requests(name):
    """[seconds since the start, kind, tokens a second or 0, seconds to the first word or 0]"""
    out = []
    for line in (logs / name).read_text().splitlines():
        if m := re.match(r"\[(\d+):(\d+)\] #\d+ (\w+)\s+(.*)", line):
            speed, first = re.search(r"(\d+) tok/s", m[4]), re.search(r"first word ([\d.]+) s", m[4])
            out.append([int(m[1]) * 60 + int(m[2]), m[3], int(speed[1]) if speed else 0, float(first[1]) if first else 0])
    return out


data = {"after": requests("chat-test-after-fix.log"), "before": requests("chat-test-before-fix.log")}
assert len(data["after"]) == 240 and sum(r[1] == "chat" for r in data["after"]) == 124
(here / "public/data.js").write_text("// Made by build.py from research/data/app. Do not edit.\nwindow.LONG_TESTS = " + json.dumps(data, separators=(",", ":")) + ";\n")
