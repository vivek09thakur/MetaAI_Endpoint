"""Mythological reel from Meta AI images (text-to-video is gated on this account, image generation is not).

Flow: hand-written 5-scene script -> Meta AI paints each scene through the logged-in meta.ai browser session
(Madhubani style, portrait) -> edge-tts deep male narration -> ffmpeg Ken Burns + caption per scene -> 9:16 reel.
Resumable: existing scenes/*.jpg and audio/*.mp3 are reused.

  .venv\\Scripts\\python.exe examples\\myth_reel.py --out E:\\Projects\\video-skill-run\\projects\\hanuman-sanjeevani
"""
import argparse, json, os, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import server  # noqa: E402

VOICE = "en-US-ChristopherNeural"
FONT = "C\\:/Windows/Fonts/georgiab.ttf"
STYLE = ("Indian Madhubani (Mithila) folk art painting, bold black outlines, flat saffron, indigo, ochre and vermilion "
         "colours, decorative fish and lotus border, vertical portrait 9:16, no text, no letters, no watermark")

SCENES = [
    {"id": "s1", "caption": "Lakshmana falls",
     "narration": "The battlefield of Lanka. Night. Lakshmana lies dying... and Rama, who never breaks, breaks. "
                  "Only one herb can save him. And it must arrive before sunrise.",
     "image": "Lakshmana lying wounded on the battlefield of Lanka at night, Rama kneeling beside him in grief, "
              "Hanuman standing behind them with folded hands, a full moon above, fallen arrows on the ground"},
    {"id": "s2", "caption": "The leap north",
     "narration": "Hanuman does not wait. He leaps... across the sea, across the kingdoms, across the frozen Himalayas... "
                  "racing the night itself.",
     "image": "Hanuman leaping through the night sky over the sea and snowy Himalayan peaks, stars and a crescent moon, "
              "mace in hand, his cloth flying behind him"},
    {"id": "s3", "caption": "Which herb is the Sanjeevani?",
     "narration": "On the mountain of Dronagiri, thousands of herbs glow in the dark. But which one is the Sanjeevani? "
                  "Hanuman does not know. And the sky is already turning grey.",
     "image": "Hanuman standing on the Dronagiri mountain at night among thousands of glowing luminous herbs and flowers, "
              "scratching his head in confusion, the first grey light of dawn on the horizon"},
    {"id": "s4", "caption": "He lifts the whole mountain",
     "narration": "So he does the unthinkable. He wraps his arms around the mountain... and lifts it. The whole mountain. "
                  "And he carries it back across the sky.",
     "image": "Hanuman flying at sunrise over the ocean carrying the whole Dronagiri mountain on his palm, glowing herbs "
              "on the mountain, a large rising sun behind him, the shore of Lanka ahead"},
    {"id": "s5", "caption": "Devotion carries everything",
     "narration": "Lakshmana opens his eyes before dawn. Hanuman never claimed to be wise... he simply refused to fail "
                  "the one he loved. Sometimes devotion does not choose. It carries everything.",
     "image": "Lakshmana standing healed at dawn, Rama embracing Hanuman with joy, monkeys of the vanara army celebrating "
              "around them, a rising sun and flying birds"},
]

IMG_JS = ("JSON.stringify(Array.from(document.querySelectorAll('img[src]'))"
          ".filter(i=>i.src.includes('fbcdn')&&i.naturalWidth>=900).map(i=>({w:i.naturalWidth,h:i.naturalHeight,s:i.src})))")
TEXT_JS = "document.body.innerText.slice(-400)"


def sh(*cmd, timeout=600):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {r.stderr[-800:]}")
    return r.stdout


def probe_duration(path):
    return float(sh("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path).strip())


class Painter:
    """Image generation through the logged-in meta.ai session (same browser the chat endpoint uses)."""

    def __init__(self):
        from metaai_api import MetaAI
        from metaai_api.browser import BrowserBackend
        server.load_env()
        os.environ["PATH"] = str(HERE / "node_modules" / ".bin") + os.pathsep + os.environ.get("PATH", "")
        ai = MetaAI(cookies=server.cookies())
        self.b = BrowserBackend(cookies=ai.cookies, headed=False, session_name=ai.session_name, user_agent=ai.user_agent)
        native = HERE / "node_modules" / "agent-browser" / "bin" / "agent-browser-win32-x64.exe"
        if native.is_file():
            self.b._ab = str(native)
        self.b.setup()

    def ev(self, js):
        out = self.b._run("eval", js, json_output=True, timeout=15)
        return (out.get("data") or {}).get("result") if isinstance(out, dict) else None

    def ensure(self):
        """The tab sometimes ends up on about:blank (page crash); bring the logged-in meta.ai page back."""
        try:
            href = self.ev("location.href") or ""
        except Exception:
            href = ""
        if "meta.ai" not in href:
            print("browser lost the meta.ai page, reopening", file=sys.stderr, flush=True)
            self.b.setup()

    def paint(self, prompt, timeout=240):
        self.ensure()
        self.b.new_chat()
        before = {i["s"] for i in json.loads(self.ev(IMG_JS) or "[]")}
        snap = self.b._run("snapshot", "-i", json_output=True, timeout=15)
        ref = self.b._find_input(snap)
        if ref:
            self.b._run("click", ref)
        self.b._run("fill", "@last", "Create an image: " + prompt, timeout=10)
        time.sleep(0.5)
        self.b._run("press", "Enter")
        deadline, stable, last = time.time() + timeout, 0, None
        while time.time() < deadline:
            time.sleep(5)
            try:
                imgs = [i for i in json.loads(self.ev(IMG_JS) or "[]") if i["s"] not in before]
            except Exception:
                imgs = []
            if imgs:
                best = max(imgs, key=lambda i: i["w"] * i["h"])
                stable = stable + 1 if best["s"] == last else 0
                last = best["s"]
                if stable >= 1:
                    return best
            else:
                text = (self.ev(TEXT_JS) or "").lower()
                if "can't" in text and "image" in text and "right now" in text:
                    raise RuntimeError("Meta AI refused: " + text[-200:])
        raise TimeoutError("no image within %ds" % timeout)

    def close(self):
        self.b.close()


def download(url, dest: Path):
    raw = dest.with_suffix(".bin")
    sh("curl.exe", "-sSL", "--fail", "-o", raw, url, timeout=120)
    sh("ffmpeg", "-y", "-v", "error", "-i", raw, "-q:v", "2", dest)  # normalises avif/webp/jpg to jpg
    raw.unlink()


def make_images(out: Path, only=None):
    scenes = [s for s in SCENES if not only or s["id"] in only]
    todo = [s for s in scenes if not (out / "scenes" / f"{s['id']}.jpg").is_file()]
    if not todo:
        print("images: all cached")
        return
    (out / "scenes").mkdir(parents=True, exist_ok=True)
    painter = Painter()
    try:
        for s in todo:
            dest = out / "scenes" / f"{s['id']}.jpg"
            for attempt in (1, 2):
                started = time.time()
                try:
                    img = painter.paint(f"{s['image']}. {STYLE}")
                    download(img["s"], dest)
                    print(f"{s['id']}: {img['w']}x{img['h']} in {time.time() - started:.0f}s", flush=True)
                    break
                except Exception as e:
                    print(f"{s['id']} attempt {attempt} failed: {e}", file=sys.stderr, flush=True)
                    if attempt == 2:
                        raise
    finally:
        painter.close()


def _tts(text, path):
    # edge-tts is installed in the system Python, not this venv
    py = os.environ.get("TTS_PYTHON") or shutil.which("python") or sys.executable
    sh(py, "-m", "edge_tts", "--voice", VOICE, "--rate=-6%", "--pitch=-2Hz", "--text", text, "--write-media", path, timeout=120)


def make_voice(out: Path):
    (out / "audio").mkdir(exist_ok=True)
    for s in SCENES:
        p = out / "audio" / f"{s['id']}.mp3"
        if p.is_file() and p.stat().st_size > 1000:
            continue
        for attempt in range(3):
            try:
                _tts(s["narration"], p)
                probe_duration(p)
                break
            except Exception as e:
                p.unlink(missing_ok=True)
                if attempt == 2:
                    raise
                print(f"tts {s['id']} retry: {e}", file=sys.stderr)
        print(f"voice {s['id']}: {probe_duration(p):.1f}s", flush=True)


def make_clip(out: Path, i, s):
    img, mp3 = out / "scenes" / f"{s['id']}.jpg", out / "audio" / f"{s['id']}.mp3"
    clip = out / "clips" / f"{s['id']}.mp4"
    d = probe_duration(mp3) + (1.4 if i == 0 else 0.9)
    zoom = f"(1+0.10*t/{d:.3f})" if i % 2 == 0 else f"(1.10-0.10*t/{d:.3f})"
    cap = out / "clips" / f"{s['id']}.txt"
    cap.write_text(s["caption"], encoding="utf-8")
    vf = (f"scale=1296:2304:flags=lanczos,scale=w='trunc(1296*{zoom}/2)*2':h=-2:eval=frame,crop=1080:1920,"
          f"fade=t=in:d=0.6,fade=t=out:st={d - 0.6:.3f}:d=0.6,"
          f"drawtext=fontfile='{FONT}':textfile='{str(cap).replace(chr(92), '/').replace(':', chr(92) + ':')}':"
          f"fontsize=58:fontcolor=white:borderw=3:bordercolor=black@0.8:x=(w-text_w)/2:y=h-330:"
          f"box=1:boxcolor=0x1a0a2e@0.55:boxborderw=22,format=yuv420p")
    af = f"adelay=400|400,apad=whole_dur={d:.3f},afade=t=out:st={d - 0.5:.3f}:d=0.5"
    sh("ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "30", "-t", f"{d:.3f}", "-i", img, "-i", mp3,
       "-vf", vf, "-af", af, "-t", f"{d:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-r", "30",
       "-c:a", "aac", "-b:a", "160k", "-ar", "44100", clip)
    return clip


def assemble(out: Path):
    (out / "clips").mkdir(exist_ok=True)
    clips = [make_clip(out, i, s) for i, s in enumerate(SCENES)]
    lst = out / "clips" / "list.txt"
    lst.write_text("".join(f"file '{c.as_posix()}'\n" for c in clips), encoding="utf-8")
    final = out / "final.mp4"
    sh("ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-movflags", "+faststart", final)
    sh("ffmpeg", "-y", "-v", "error", "-i", out / "scenes" / "s4.jpg", "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
       "-q:v", "3", out / "thumb.jpg")
    dur = probe_duration(final)
    meta = {"title": "Why Hanuman carried a whole mountain", "topic": "Hanuman and the Sanjeevani",
            "description": "Lakshmana is dying and only one herb can save him. Hanuman cannot tell which one it is, "
                           "so he brings the whole mountain.\n\n#shorts #ramayana #hanuman #hinduism #mythology #folkart #madhubani",
            "hashtags": ["#shorts", "#ramayana", "#hanuman", "#hinduism", "#mythology", "#folkart", "#madhubani"],
            "category": "education", "format": "short", "duration": round(dur, 2), "voice": VOICE,
            "generator": "myth-reel (Meta AI images + edge-tts + ffmpeg)",
            "scenes": [{k: s[k] for k in ("id", "caption", "narration")} for s in SCENES]}
    (out / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"final: {final}  {dur:.1f}s")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", nargs="*", help="regenerate only these scene ids (deletes their cached image)")
    ap.add_argument("--skip-images", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.only:
        for sid in a.only:
            (out / "scenes" / f"{sid}.jpg").unlink(missing_ok=True)
    if not a.skip_images:
        make_images(out, a.only)
    make_voice(out)
    assemble(out)


if __name__ == "__main__":
    main()
