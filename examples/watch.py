"""Watch the current meta.ai page: print new text / media every 5 s, then screenshot."""
import json, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
AB = HERE / "node_modules" / "agent-browser" / "bin" / "agent-browser-win32-x64.exe"
OUT = HERE / "examples" / "out"
secs = int(sys.argv[1]) if len(sys.argv) > 1 else 150

MEDIA_JS = ("JSON.stringify(Array.from(document.querySelectorAll('video[src],video source[src],img[src]'))"
            ".map(e=>({t:e.tagName,w:e.naturalWidth||e.videoWidth||0,h:e.naturalHeight||e.videoHeight||0,s:(e.src||'').slice(0,90)}))"
            ".filter(x=>x.s.includes('fbcdn')))")
TEXT_JS = "document.body.innerText.slice(-700)"


def ev(js):
    r = subprocess.run([str(AB), "--session", "metaai", "eval", js, "--json"], capture_output=True, text=True, timeout=20)
    try:
        return json.loads(r.stdout).get("data", {}).get("result")
    except Exception:
        return r.stdout.strip()[:300]


last = None
end = time.time() + secs
while time.time() < end:
    media = ev(MEDIA_JS)
    text = ev(TEXT_JS)
    cur = (media, text)
    if cur != last:
        print(f"--- {int(end - time.time())}s left\nTEXT: {text!r}\nMEDIA: {media}", flush=True)
        last = cur
    time.sleep(5)
subprocess.run([str(AB), "--session", "metaai", "screenshot", str(OUT / "page.png")], capture_output=True, text=True, timeout=30)
print("screenshot:", OUT / "page.png")
