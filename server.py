from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).parent
MODEL = "meta-ai"
MODE_BUTTON = '[data-testid="composer-mode-dropdown-button"]'
MODE_INSTANT = '[data-testid="composer-mode-option-think_fast"]'
MODE_JS = "(() => { const b = document.querySelector('[data-testid=\"composer-mode-dropdown-button\"]'); return b ? b.textContent.trim() : ''; })()"
LOGGED_OUT_JS = "(() => !!document.querySelector('[data-testid=\"login-button\"]'))()"
REPLY_JS = (
    "(() => {"
    " const all = Array.from(document.querySelectorAll('[role=\"article\"]')).filter(a => /Meta AI response/.test(a.getAttribute('aria-label') || ''));"
    " const last = all[all.length - 1];"
    " if (!last) return JSON.stringify({count: 0, done: false, text: ''});"
    " const done = Array.from(last.querySelectorAll('button')).some(b => /Copy response|Like this response/.test((b.getAttribute('aria-label') || '') + ' ' + b.textContent));"
    " const copy = last.cloneNode(true);"
    " copy.querySelectorAll('button').forEach(b => b.remove());"
    " return JSON.stringify({count: all.length, done: done, text: (copy.innerText || copy.textContent || '').trim()});"
    "})()"
)
JSON_ONLY = "Reply with one JSON object only. No code fences and no other words."


class LoggedOut(RuntimeError):
    pass


def load_env() -> None:
    path = HERE / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            if value.strip():
                os.environ.setdefault(key.strip(), value.strip())


def cookies() -> dict[str, str]:
    need = {"datr": "META_AI_DATR", "ecto_1_sess": "META_AI_ECTO_1_SESS"}
    # strip: a value pasted into a GitHub secret or a CRLF .env may carry a trailing newline / \r, which Chrome rejects as an invalid cookie
    env = {name: (os.environ.get(name) or "").strip().strip('"').strip("'") for name in [*need.values(), "META_AI_ABRA_SESS"]}
    missing = [name for name in need.values() if not env[name]]
    if missing:
        raise LoggedOut("These cookies are not filled in yet in .env: " + ", ".join(missing))
    out = {cookie: env[name] for cookie, name in need.items()}
    if env["META_AI_ABRA_SESS"]:
        out["abra_sess"] = env["META_AI_ABRA_SESS"]
    return out


def flatten(messages: list[dict]) -> str:
    parts = []
    for m in messages:
        content = m.get("content") or ""
        if isinstance(content, list):
            content = "\n".join(p.get("text", "") for p in content if isinstance(p, dict))
        role = m.get("role")
        if role == "system":
            parts.append("Instructions to follow exactly:\n" + content)
        elif role == "assistant":
            parts.append("Your earlier reply:\n" + content)
        else:
            parts.append(content)
    return "\n\n".join(p for p in parts if p.strip())


class MetaChat:
    def __init__(self, headed: bool = False):
        self.headed = headed
        self.lock = threading.Lock()
        self.ai = None
        self.before = 0
        self.stats = {"requests": 0, "failures": 0, "last_ok": None, "last_seconds": None, "last_error": None}

    def _eval(self, js: str):
        out = self.ai._browser._run("eval", js, json_output=True, timeout=15)
        return (out.get("data") or {}).get("result") if isinstance(out, dict) else None

    def _replies(self) -> dict:
        try:
            return json.loads(self._eval(REPLY_JS) or "{}")
        except Exception:
            return {}

    def _before_send(self, _mode: str = "Instant") -> None:
        browser = self.ai._browser
        if self._eval(LOGGED_OUT_JS) is True:
            raise LoggedOut("Meta AI shows its logged-out page. The cookies have expired: copy fresh ones into .env and start again.")
        try:
            if self._eval(MODE_JS) == "Thinking":
                browser._run("click", MODE_BUTTON, timeout=10)
                time.sleep(0.6)
                browser._run("click", MODE_INSTANT, timeout=10)
                time.sleep(0.4)
        except Exception:
            pass
        count = self._replies().get("count", 0)
        for _ in range(4):
            if not count:
                break
            time.sleep(1)
            count = self._replies().get("count", 0)
        self.before = count

    def _wait(self, timeout: int):
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(1.2)
            state = self._replies()
            if state.get("done") and state.get("text") and state.get("count", 0) > self.before:
                return [], state["text"]
        raise RuntimeError("Meta AI did not finish its reply in time.")

    def _start(self) -> None:
        from metaai_api import MetaAI
        from metaai_api.browser import BrowserBackend
        ai = MetaAI(cookies=cookies(), headed=self.headed)
        browser = BrowserBackend(cookies=ai.cookies, headed=ai.headed, session_name=ai.session_name, user_agent=ai.user_agent)
        native = HERE / "node_modules" / "agent-browser" / "bin" / "agent-browser-win32-x64.exe"
        if native.is_file():
            browser._ab = str(native)
        browser.setup()
        browser._switch_mode = self._before_send
        browser._wait_for_response = self._wait
        ai._browser = browser
        ai.generation_api.browser = browser
        self.ai = ai

    def stop(self) -> None:
        try:
            if self.ai is not None:
                self.ai.close()
        except Exception:
            pass
        self.ai = None

    def ask(self, prompt: str) -> str:
        line = prompt.replace("\r", "").replace("\n", " \\n ")
        with self.lock:
            self.stats["requests"] += 1
            started = time.time()
            error: Exception = RuntimeError("Meta AI could not be reached.")
            for _attempt in range(2):
                try:
                    if self.ai is None:
                        self._start()
                    reply = self.ai.prompt(line, new_conversation=True)
                    text = (reply.get("message") if isinstance(reply, dict) else str(reply or "")) or ""
                    if not text.strip():
                        raise RuntimeError("Meta AI returned no text.")
                    self.stats.update(last_ok=time.strftime("%Y-%m-%d %H:%M:%S"), last_seconds=round(time.time() - started, 1), last_error=None)
                    return text.strip()
                except LoggedOut as e:
                    error = e
                    self.stop()
                    break
                except Exception as e:
                    error = e
                    self.stop()
            self.stats["failures"] += 1
            self.stats["last_error"] = f"{type(error).__name__}: {error}"
            raise error


def unfence(text: str) -> str:
    m = re.match(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", text, flags=re.S)
    return m.group(1) if m else text


def log(ok: bool, seconds: float, sent: int, got: int) -> None:
    try:
        with (HERE / "endpoint.log").open("a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {'ok ' if ok else 'err'} {seconds:6.1f}s sent={sent} got={got}\n")
    except OSError:
        pass


def make_handler(chat: MetaChat, key: str | None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

        def _send(self, status: int, body: bytes, ctype: str = "application/json") -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, obj) -> None:
            self._send(status, json.dumps(obj).encode("utf-8"))

        def _fail(self, status: int, message: str, kind: str = "invalid_request_error") -> None:
            self._json(status, {"error": {"message": message, "type": kind}})

        def do_GET(self) -> None:
            path = self.path.rstrip("/")
            if path in ("", "/healthz", "/v1/healthz"):
                return self._json(200, {"ok": True, "model": MODEL, "browser_running": chat.ai is not None, **chat.stats})
            if path in ("/v1/models", "/models"):
                return self._json(200, {"object": "list", "data": [{"id": MODEL, "object": "model", "owned_by": "meta-ai-web"}]})
            self._fail(404, "Nothing is at that address.")

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.path.rstrip("/") not in ("/v1/chat/completions", "/chat/completions"):
                return self._fail(404, "Nothing is at that address.")
            if key and self.headers.get("Authorization") != f"Bearer {key}":
                return self._fail(401, "Wrong or missing key.", "authentication_error")
            try:
                body = json.loads(raw or b"{}")
                prompt = flatten(body.get("messages") or [])
            except (ValueError, AttributeError):
                return self._fail(400, "The request body must be JSON with a messages list.")
            if not prompt.strip():
                return self._fail(400, "The messages list is empty.")
            if len(prompt) > 28000:
                return self._fail(413, "The prompt is too long for Meta AI's chat box (28,000 characters at most).")
            wants_json = (body.get("response_format") or {}).get("type") in ("json_object", "json_schema")
            started = time.time()
            try:
                text = chat.ask(prompt + ("\n\n" + JSON_ONLY if wants_json else ""))
            except LoggedOut as e:
                log(False, time.time() - started, len(prompt), 0)
                return self._fail(401, str(e), "authentication_error")
            except Exception as e:
                log(False, time.time() - started, len(prompt), 0)
                return self._fail(502, f"{type(e).__name__}: {e}", "upstream_error")
            if wants_json:
                text = unfence(text)
            log(True, time.time() - started, len(prompt), len(text))
            base = {"id": f"metaai-{int(time.time() * 1000)}", "created": int(time.time()), "model": MODEL}
            if body.get("stream"):
                first = {**base, "object": "chat.completion.chunk",
                         "choices": [{"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": None}]}
                last = {**base, "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
                return self._send(200, f"data: {json.dumps(first)}\n\ndata: {json.dumps(last)}\n\ndata: [DONE]\n\n".encode("utf-8"), "text/event-stream")
            self._json(200, {**base, "object": "chat.completion",
                             "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]})

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description="A local OpenAI-style endpoint that answers through Meta AI's website.")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--check", action="store_true", help="send one test prompt, print the reply, and exit")
    args = ap.parse_args()
    load_env()
    os.environ["PATH"] = str(HERE / "node_modules" / ".bin") + os.pathsep + os.environ.get("PATH", "")
    chat = MetaChat(headed=os.environ.get("ENDPOINT_HEADED", "").lower() == "true")
    try:
        cookies()
    except LoggedOut as e:
        sys.exit(str(e))
    if args.check:
        started = time.time()
        try:
            reply = chat.ask("Reply with exactly: OK")
            print(f"Meta AI replied in {time.time() - started:.0f}s: {reply!r}")
        except Exception as e:
            sys.exit(f"Check failed: {type(e).__name__}: {e}")
        finally:
            chat.stop()
        return
    port = args.port or int(os.environ.get("ENDPOINT_PORT") or 8011)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(chat, os.environ.get("ENDPOINT_KEY") or None))
    print(f"Meta AI endpoint at http://127.0.0.1:{port}/v1  (model: {MODEL}). Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
        chat.stop()


if __name__ == "__main__":
    main()
