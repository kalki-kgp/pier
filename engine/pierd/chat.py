"""Answering OpenAI chat requests from a runtime: used by pierd itself and by the Qwen4 worker."""

import json
import os
import time
from http.server import BaseHTTPRequestHandler


class ChatHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "pierd/0.1"

    def log_message(self, *a):
        if os.environ.get("PIER_LOG"):
            super().log_message(*a)

    def _json(self, code: int, body) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self._cors()
        self.end_headers()
        self.wfile.write(data)

    def _cors(self):
        if origin := self.headers.get("Origin"):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def _error(self, code: int, message: str, kind: str = "invalid_request_error"):
        self._json(code, {"error": {"message": message, "type": kind}})

    def body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def chat(self, rt, body: dict):
        if rt.state != "ready":
            return self._error(503, "No model is loaded", "server_error")
        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            return self._error(400, "messages is required")
        for m in messages:  # flatten OpenAI content parts to text
            if isinstance(m.get("content"), list):
                m["content"] = "".join(p.get("text", "") for p in m["content"] if isinstance(p, dict))
        stream = rt.generate(messages, body)
        created, model = int(time.time()), rt.repo

        if not body.get("stream"):
            said, usage, reason = {"text": "", "reasoning": ""}, {}, "stop"
            for kind, val in stream:
                if kind in said:
                    said[kind] += val
                elif kind == "error":
                    return self._error(500, val, "server_error")
                else:
                    reason, usage = val["finish_reason"], val
            return self._json(200, {
                "id": stream.id, "object": "chat.completion", "created": created, "model": model,
                "choices": [{"index": 0, "finish_reason": reason, "message": {
                    "role": "assistant", "content": said["text"],
                    **({"reasoning": said["reasoning"]} if said["reasoning"] else {})}}],
                "usage": {"prompt_tokens": usage.get("prompt_tokens", 0),
                          "completion_tokens": usage.get("completion_tokens", 0),
                          "total_tokens": usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0)},
            })

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self._cors()
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        def chunk(delta, reason=None, extra=None):
            obj = {"id": stream.id, "object": "chat.completion.chunk", "created": created, "model": model,
                   "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
            if extra:
                obj.update(extra)
            self.wfile.write(f"data: {json.dumps(obj)}\n\n".encode())
            self.wfile.flush()

        try:
            chunk({"role": "assistant", "content": ""})
            for kind, val in stream:
                if kind in ("text", "reasoning"):
                    chunk({"content" if kind == "text" else kind: val})
                elif kind == "error":
                    self.wfile.write(f"data: {json.dumps({'error': {'message': val}})}\n\n".encode())
                    break
                else:
                    usage = {"prompt_tokens": val["prompt_tokens"], "completion_tokens": val["completion_tokens"],
                             "total_tokens": val["prompt_tokens"] + val["completion_tokens"]}
                    chunk({}, val["finish_reason"], {"usage": usage})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            stream.cancelled = True  # client went away; stop generating for it


class Speech:
    """Turns words into text for the client: thinking apart from the answer, cut at stop strings."""

    def __init__(self, tok, ends, prompt, stops, stream):
        self.tok, self.ends, self.s = tok, ends, stream
        self.stops = [x for x in ([stops] if isinstance(stops, str) else stops or []) if x]
        self.open, self.shut = (tok.convert_tokens_to_ids(t) if tok.has_thinking else None
                                for t in ("<think>", "</think>"))
        last = next((w for w in reversed(prompt) if w in (self.open, self.shut) and w is not None), None)
        self.thinking = last is not None and last == self.open
        self.text, self.sent, self.cut, self.reason = "", 0, False, "length"
        self.d = tok.detokenizer
        self.d.reset()

    def add(self, words) -> bool:
        for w in words:
            if w in self.ends:
                self.reason = "stop"
                break
            if w is not None and w in (self.open, self.shut):
                self._flush(final=True)
                self.thinking = w == self.open
                self.text, self.sent = "", 0
                self.d.reset()
                continue
            self.d.add_token(w)
        return self._flush() or self.s.cancelled

    def _flush(self, final=False) -> bool:
        if final:
            self.d.finalize()
        self.text += self.d.last_segment
        if self.thinking:
            self.s.put(self.text[self.sent:], "reasoning")
            self.sent = len(self.text)
            return False
        hit = min((i for x in self.stops if (i := self.text.find(x)) >= 0), default=None)
        if hit is not None:
            self.s.put(self.text[self.sent:hit])
            self.sent, self.cut, self.reason = max(self.sent, hit), True, "stop"
            return True
        # Hold back an ending that could be the start of a stop string.
        held = 0 if final else max((n for x in self.stops for n in range(1, len(x)) if self.text.endswith(x[:n])), default=0)
        self.s.put(self.text[self.sent:len(self.text) - held])
        self.sent = max(self.sent, len(self.text) - held)
        return False

    def close(self):
        if not self.cut:
            self._flush(final=True)
