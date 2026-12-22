"""Probe: can the logged-in meta.ai session make a video? Prints the reply text, any media URLs, and saves a screenshot."""
import json, os, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import server  # noqa: E402  (defines load_env() and cookies())

server.load_env()
os.environ["PATH"] = str(HERE / "node_modules" / ".bin") + os.pathsep + os.environ.get("PATH", "")

from metaai_api import MetaAI  # noqa: E402
from metaai_api.browser import BrowserBackend  # noqa: E402

OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "examples" / "out"
OUT.mkdir(parents=True, exist_ok=True)
PROMPT = sys.argv[1] if len(sys.argv) > 1 else (
    "Create a video of Hanuman flying across the ocean at sunset, carrying the Sanjeevani mountain on his palm, "
    "Indian folk art style, cinematic")

MEDIA_JS = ("JSON.stringify(Array.from(document.querySelectorAll('video[src],video source[src],img[src],a[href]'))"
            ".map(e=>e.src||e.href).filter(s=>s&&(s.includes('fbcdn')||s.includes('.mp4'))))")
TEXT_JS = ("(()=>{const m=document.querySelectorAll('[class*=\"assistant-message\"],[data-testid*=\"message\"]');"
           "return m.length?m[m.length-1].textContent.trim():''})()")

ai = MetaAI(cookies=server.cookies())
browser = BrowserBackend(cookies=ai.cookies, headed=False, session_name=ai.session_name, user_agent=ai.user_agent)
native = HERE / "node_modules" / "agent-browser" / "bin" / "agent-browser-win32-x64.exe"
if native.is_file():
    browser._ab = str(native)
browser.setup()


def ev(js):
    out = browser._run("eval", js, json_output=True, timeout=15)
    return (out.get("data") or {}).get("result") if isinstance(out, dict) else None


try:
    browser.new_chat()
except Exception:
    pass
print("sending:", PROMPT, flush=True)
snapshot = browser._run("snapshot", "-i", json_output=True, timeout=15)
ref = browser._find_input(snapshot)
if ref:
    browser._run("click", ref)
browser._run("fill", "@last", PROMPT, timeout=10)
time.sleep(0.5)
browser._run("press", "Enter")

deadline = time.time() + int(os.environ.get("VIDEO_WAIT", "420"))
last_text, media, prev_media = "", [], None
while time.time() < deadline:
    time.sleep(5)
    try:
        media = json.loads(ev(MEDIA_JS) or "[]")
    except Exception:
        media = []
    text = ev(TEXT_JS) or ""
    if text != last_text:
        last_text = text
        print(f"[{int(deadline - time.time())}s left] text: {text[:160]!r}", flush=True)
    vids = [u for u in media if ".mp4" in u or "video" in u]
    if vids or (media and media == prev_media):
        break
    prev_media = media
browser._run("screenshot", str(OUT / "meta_video_probe.png"), timeout=20)
print("\nURL:", ev("location.href"))
print("TEXT:", last_text[:600])
print("MEDIA:", json.dumps(media, indent=1)[:3000])
(OUT / "probe.json").write_text(json.dumps({"prompt": PROMPT, "text": last_text, "media": media}, indent=1), encoding="utf-8")
