"""Animated take on the Hanuman reel: a 2D cutout rig instead of Ken Burns on one painting.

Per scene Meta AI paints an *empty* background plate plus every character on a flat magenta plate.
The characters are keyed out and trimmed (PIL), then ffmpeg moves the layers: Hanuman leaps across
the frame, figures sway and breathe, monkeys hop, birds drift, the plate pans, sun rays turn, herbs pulse.

  python examples\\myth_rig.py --out E:\\Projects\\video-skill-run\\projects\\hanuman-sanjeevani

Run with the system Python (PIL, numpy, edge-tts); metaai_api is picked up from the repo's .venv.
Assets are cached under <out>/rig; use --redo s2 s5:birds to repaint a scene or one layer.
"""
import argparse, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

EX = Path(__file__).resolve().parent
sys.path.insert(0, str(EX.parent / ".venv" / "Lib" / "site-packages"))
sys.path.insert(0, str(EX))
from myth_reel import SCENES, FONT, VOICE, Painter, sh, probe_duration, make_voice  # noqa: E402

W, H, FPS = 1080, 1920, 30
STYLES = {
    "madhubani": {
        "font": FONT,
        "plate": ("bright magenta", "#FF00FF, a purple-pink, not red", (255, 0, 255)),
        "bg": "Indian Madhubani (Mithila) folk art painting, bold black outlines, flat saffron, indigo, ochre and vermilion "
              "colours, edge-to-edge composition with no frame and no border, vertical portrait 9:16, no text, no watermark",
        "cut": "Indian Madhubani (Mithila) folk art style, bold black outlines, flat saffron, ochre, vermilion and indigo "
               "colours, no magenta or pink anywhere in the figure"},
    "cel": {
        "font": "C\\:/Windows/Fonts/seguibl.ttf",
        "plate": ("bright green", "#00FF00, pure chroma-key green", (0, 255, 0)),
        "bg": "modern 2D animated feature film background art, lineless flat cel-shaded shapes with soft gouache texture "
              "and fine speckled grain, no black outlines, warm palette of coral, peach, saffron and burnt orange with teal "
              "and deep plum for shadows and night, soft cinematic light, edge-to-edge composition with no frame, "
              "vertical portrait 9:16, no text, no watermark",
        "cut": "modern 2D animated feature film character design, lineless flat cel-shaded shapes with soft painterly "
               "texture, no black outlines, angular stylised faces with expressive closed or almond eyes, warm palette of "
               "coral, saffron, burnt orange and teal. Rama has teal-blue skin, long black hair in a high topknot, a small "
               "saffron crown, orange dhoti and rudraksha beads; Lakshmana looks like Rama but with golden skin; Hanuman "
               "has a rose-pink face, golden crown, saffron and orange robes and a long tail. No green anywhere in the figures"},
}
CUR = STYLES["madhubani"]


def plate_prompt():
    name, hexdesc, _ = CUR["plate"]
    return (f"isolated on a completely flat, solid, uniform {name} background ({hexdesc}): nothing else behind the "
            "figure, no ground, no shadow, no border, no frame, no patterns, no text. Vertical portrait 9:16")

# x/y are canvas fractions of the layer centre (for 'sway' y is the feet, the pivot); w is width as a canvas fraction.
# Layers are drawn in list order (first = furthest back).
RIG = {
    "s1": {"cam": "push",
           "bg": "an empty battlefield of Lanka at night with no people and no animals: bare ground with scattered fallen "
                 "arrows and broken bows, distant fort walls and palm trees, a large full moon and stars above",
           "layers": [
               {"id": "hanuman", "w": 0.30, "x": 0.78, "y": 0.37, "motion": "bob", "enter": 260,
                "prompt": "a single full-body figure of Hanuman standing with folded hands in prayer, sorrowful face, "
                          "tail curling up behind him"},
               {"id": "pair", "w": 0.70, "x": 0.46, "y": 0.60, "motion": "breathe",
                "prompt": "two figures together as one group: Lakshmana lying wounded on the ground with eyes closed, and "
                          "Rama with blue skin kneeling beside him holding his hand with a grieving face"}]},
    "s2": {"cam": "pan", "pan": "left",
           "bg": "an empty landscape with no people and no animals: night sky over the sea and snowy Himalayan peaks, "
                 "stars and a crescent moon",
           "layers": [
               {"id": "hanuman", "w": 0.68, "motion": "fly", "from": (-0.28, 0.80), "to": (1.20, 0.20), "tilt": -6,
                "prompt": "a single full-body figure of Hanuman leaping mid-air, mace raised in one hand, cloth flying "
                          "behind him"}]},
    "s3": {"cam": "push", "glow": True,
           "bg": "an empty mountain scene with no people and no animals: the peak of Dronagiri mountain at night covered "
                 "in thousands of glowing luminous herbs and flowers, stars above, the first grey light of dawn on the horizon",
           "layers": [
               {"id": "hanuman", "w": 0.50, "x": 0.50, "y": 0.70, "motion": "sway",
                "prompt": "a single full-body figure of Hanuman standing and scratching his head with one hand, confused "
                          "face, looking down"}]},
    "s4": {"cam": "pan", "pan": "right", "rays": (0.50, 0.20),
           "bg": "an empty seascape with no people and no animals: a large rising sun over the ocean at dawn, waves, "
                 "clouds, the shore of Lanka with a temple in the distance",
           "layers": [
               {"id": "hanuman", "w": 1.0, "motion": "fly", "from": (1.45, 0.30), "to": (-0.50, 0.37), "tilt": 0,
                "prompt": "a single full-body figure of Hanuman flying horizontally and carrying a whole mountain covered "
                          "in glowing herbs on his raised palm"}]},
    "s5": {"cam": "push", "rays": (0.50, 0.12),
           "bg": "an empty landscape with no people and no animals: a rising sun at dawn over hills and trees, a small "
                 "temple, a clear sky",
           "layers": [
               {"id": "birds", "w": 0.26, "motion": "drift", "from": (1.25, 0.17), "to": (-0.30, 0.12),
                "prompt": "three small flying birds in a row, side view"},
               {"id": "lakshmana", "w": 0.30, "x": 0.19, "y": 0.52, "motion": "breathe",
                "prompt": "a single full-body figure of Lakshmana standing healed and smiling, bow on his shoulder"},
               {"id": "embrace", "w": 0.54, "x": 0.64, "y": 0.50, "motion": "breathe",
                "prompt": "two figures together as one group: Rama with blue skin embracing Hanuman warmly, both smiling"},
               {"id": "monkeys", "w": 0.70, "x": 0.50, "y": 0.95, "motion": "hop",
                "prompt": "a row of five small vanara monkeys dancing and celebrating with raised arms, as one group"}]},
}


# ---------------------------------------------------------------- assets

def to_png(url, dest: Path):
    raw = dest.with_suffix(".bin")
    sh("curl.exe", "-sSL", "--fail", "-o", raw, url, timeout=120)
    sh("ffmpeg", "-y", "-v", "error", "-i", raw, dest)
    raw.unlink()


def plate_color(src: Path):
    rgb = np.asarray(Image.open(src).convert("RGB")).astype(np.float32)
    edge = np.concatenate([rgb[:12].reshape(-1, 3), rgb[-12:].reshape(-1, 3), rgb[:, :12].reshape(-1, 3), rgb[:, -12:].reshape(-1, 3)])
    return np.median(edge, axis=0)


def off_plate(src: Path):
    return float(np.sqrt(((plate_color(src) - CUR["plate"][2]) ** 2).sum()))


def key_cut(src: Path, dst: Path):
    """Plate -> trimmed RGBA cutout. The plate colour is sampled from the image border (Meta's "magenta" drifts
    towards pink), alpha comes from the colour distance to it, then is eroded so no tinted fringe survives."""
    rgb = np.asarray(Image.open(src).convert("RGB")).astype(np.float32)
    plate = plate_color(src)
    d = np.sqrt(((rgb - plate) ** 2).sum(axis=-1))
    a = Image.fromarray((np.clip((d - 70) / 60, 0, 1) * 255).astype(np.uint8))
    a = a.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(0.6))
    a = np.asarray(a).astype(np.float32) / 255
    # whatever plate-tinted edge is left gets pushed towards the black outline it sits on
    rgb = np.where((d < 140)[..., None], rgb * 0.3, rgb)
    ys, xs = np.where(a > 0.05)
    if len(ys) == 0:
        raise RuntimeError(f"{src.name}: nothing left after keying")
    y0, y1, x0, x1 = max(ys.min() - 6, 0), min(ys.max() + 7, a.shape[0]), max(xs.min() - 6, 0), min(xs.max() + 7, a.shape[1])
    out = np.dstack([rgb, a[..., None] * 255]).astype(np.uint8)[y0:y1, x0:x1]
    Image.fromarray(out, "RGBA").save(dst)
    return out.shape[1], out.shape[0]


def make_shadow(cut: Path, dst: Path):
    """Black silhouette with blurred alpha, same pixel size as the cutout (cheap drop shadow for the rig)."""
    a = Image.open(cut).getchannel("A").filter(ImageFilter.GaussianBlur(16))
    sh = Image.new("RGBA", a.size, (0, 0, 0, 0))
    sh.putalpha(a.point(lambda v: int(v * 0.55)))
    sh.save(dst)


def make_rays(path: Path, size=2400, n=14):
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    dx, dy = xx - size / 2, yy - size / 2
    r = np.sqrt(dx ** 2 + dy ** 2) / (size / 2)
    rays = np.clip(np.cos(np.arctan2(dy, dx) * n), 0, 1) ** 4
    alpha = rays * np.clip(1 - r, 0, 1) ** 1.6 * np.clip(r * 6, 0, 1) * 0.30
    img = np.zeros((size, size, 4), np.uint8)
    img[..., :3] = (255, 236, 170)
    img[..., 3] = (alpha * 255).astype(np.uint8)
    Image.fromarray(img, "RGBA").save(path)


def make_assets(out: Path, redo):
    rig, raw, cut = out / "rig", out / "rig" / "raw", out / "rig" / "cut"
    for p in (raw, cut):
        p.mkdir(parents=True, exist_ok=True)
    for key in redo or []:
        sid, _, lid = key.partition(":")
        for p in list(raw.glob(f"{sid}_{lid or '*'}.png")) + list(cut.glob(f"{sid}_{lid or '*'}.png")) + \
                ([rig / f"{sid}_bg.png"] if not lid or lid == "bg" else []):
            p.unlink(missing_ok=True)
    jobs = []  # (dest, prompt, is_cut)
    for sid, cfg in RIG.items():
        if not (rig / f"{sid}_bg.png").is_file():
            jobs.append((rig / f"{sid}_bg.png", f"{cfg['bg']}. {CUR['bg']}", False))
        for l in cfg["layers"]:
            if not (cut / f"{sid}_{l['id']}.png").is_file():
                jobs.append((raw / f"{sid}_{l['id']}.png", f"{l['prompt']}, {CUR['cut']}, {plate_prompt()}", True))
    todo = [j for j in jobs if not j[0].is_file() or (j[2] and off_plate(j[0]) > 60)]
    pname, phex, _ = CUR["plate"]
    if todo:
        print(f"painting {len(todo)} plates", flush=True)
        painter = Painter()
        try:
            for dest, prompt, is_cut in todo:
                for attempt in (1, 2, 3):
                    t = time.time()
                    try:
                        img = painter.paint(prompt if attempt == 1 else
                                            prompt + f". The background must be exactly {pname} ({phex}), no other shade")
                        to_png(img["s"], dest)
                        drift = off_plate(dest) if is_cut else 0
                        print(f"{dest.stem}: {img['w']}x{img['h']} in {time.time() - t:.0f}s" +
                              (f" (plate off {pname} by {drift:.0f})" if drift > 60 else ""), flush=True)
                        if drift <= 60 or attempt == 3:
                            break
                    except Exception as e:
                        print(f"{dest.stem} attempt {attempt} failed: {e}", file=sys.stderr, flush=True)
                        if attempt == 3:
                            raise
        finally:
            painter.close()
    for dest, _, is_cut in jobs:
        if is_cut:
            w, h = key_cut(dest, cut / dest.name)
            (cut / f"{dest.stem}_sh.png").unlink(missing_ok=True)
            print(f"cut {dest.stem}: {w}x{h}", flush=True)
    for c in cut.glob("*.png"):
        if not c.stem.endswith("_sh") and not (cut / f"{c.stem}_sh.png").is_file():
            make_shadow(c, cut / f"{c.stem}_sh.png")
    if not (rig / "rays.png").is_file():
        make_rays(rig / "rays.png")


# ---------------------------------------------------------------- render

def layer_chain(k, l, wpx):
    f = f"[{k}:v]format=rgba,scale={wpx}:-2:flags=lanczos"
    m = l["motion"]
    if m == "sway":
        f += ",pad=iw:2*ih:0:0:color=black@0"  # pivot at the feet
    rot = {"sway": "2.2*PI/180*sin(2*PI*t/3.1)", "breathe": "0.7*PI/180*sin(2*PI*t/4.3)",
           "fly": f"({l.get('tilt', 0)}+2.5*sin(2*PI*t/1.9))*PI/180", "drift": "3*PI/180*sin(2*PI*t/1.3)"}.get(m)
    if rot:
        f += f",rotate=a='{rot}':c=black@0:ow=iw*1.12:oh=ih*1.12"
    return f + f"[l{k}]"


def layer_pos(l, d):
    m = l["motion"]
    if m in ("fly", "drift"):
        (x0, y0), (x1, y1) = l["from"], l["to"]
        p = f"((1-cos(PI*t/{d:.3f}))/2)" if m == "fly" else f"(t/{d:.3f})"
        bob = "22*sin(2*PI*t/1.6)" if m == "fly" else "14*sin(2*PI*t/1.3)"
        return (f"({x0}+({x1 - x0})*{p})*{W}-overlay_w/2", f"({y0}+({y1 - y0})*{p})*{H}-overlay_h/2+{bob}")
    cx, cy = l["x"] * W, l["y"] * H
    x = f"{cx:.0f}-overlay_w/2"
    if l.get("enter"):
        x += f"+{l['enter']}*pow(max(0\\,1-t/1.6)\\,2)"
    y = f"{cy:.0f}-overlay_h/2"
    if m == "bob":
        y += "+7*sin(2*PI*t/2.6)"
    elif m == "breathe":
        y += "+4*sin(2*PI*t/4.3)"
    elif m == "hop":
        y += "-30*abs(sin(2*PI*t/0.75))"
    return x, y


def render_scene(out: Path, i, s, cfg):
    sid = s["id"]
    rig, clips = out / "rig", out / "clips_rig"
    clips.mkdir(exist_ok=True)
    mp3 = out / "audio" / f"{sid}.mp3"
    d = probe_duration(mp3) + (1.4 if i == 0 else 0.9)
    ins, fc, n = [], [], 0

    def src(path):
        nonlocal n
        ins.extend(["-loop", "1", "-framerate", str(FPS), "-t", f"{d:.3f}", "-i", str(path)])
        n += 1
        return n - 1

    k = src(rig / f"{sid}_bg.png")
    if cfg["cam"] == "pan":
        p = f"t/{d:.3f}" if cfg["pan"] == "left" else f"(1-t/{d:.3f})"
        bg = f"[{k}:v]scale=1296:2304:flags=lanczos,crop={W}:{H}:x='(iw-ow)*{p}':y='(ih-oh)/2'"
    else:
        bg = f"[{k}:v]scale={W}:{H}:flags=lanczos"
    if cfg.get("glow"):
        bg += ",eq=brightness='0.07*sin(2*PI*t/1.7)':eval=frame"
    fc.append(bg + "[v0]")
    cur = "v0"
    if cfg.get("rays"):
        k = src(rig / "rays.png")
        fc.append(f"[{k}:v]format=rgba,rotate=a='0.09*t':c=black@0[rays]")
        rx, ry = cfg["rays"][0] * W - 1200, cfg["rays"][1] * H - 1200
        fc.append(f"[{cur}][rays]overlay=x={rx:.0f}:y={ry:.0f}:format=auto[vr]")
        cur = "vr"
    for l in cfg["layers"]:
        k = src(rig / "cut" / f"{sid}_{l['id']}.png")
        ks = src(rig / "cut" / f"{sid}_{l['id']}_sh.png")
        wpx = int(round(l["w"] * W / 2)) * 2
        fc.append(layer_chain(k, l, wpx))
        # pre-blurred drop shadow so the cutout separates from the busy plate (not rotated: cheap, and unnoticeable)
        fc.append(f"[{ks}:v]format=rgba,scale={wpx}:-2" + (",pad=iw:2*ih:0:0:color=black@0" if l["motion"] == "sway" else "") + f"[h{k}]")
        x, y = layer_pos(l, d)
        fc.append(f"[{cur}][h{k}]overlay=x='{x}+8':y='{y}+14':format=auto[vh{k}]")
        fc.append(f"[vh{k}][l{k}]overlay=x='{x}':y='{y}':format=auto[v{k}]")
        cur = f"v{k}"
    zoom = f"(1+{0.08 if cfg['cam'] == 'push' else 0.03}*t/{d:.3f})"
    cap = clips / f"{sid}.txt"
    cap.write_text(s["caption"], encoding="utf-8")
    capf = str(cap).replace("\\", "/").replace(":", "\\:")
    fc.append(f"[{cur}]scale=w='trunc({W}*{zoom}/2)*2':h=-2:eval=frame,crop={W}:{H},"
              f"fade=t=in:d=0.6,fade=t=out:st={d - 0.6:.3f}:d=0.6,"
              f"drawtext=fontfile='{CUR['font']}':textfile='{capf}':fontsize=58:fontcolor=white:borderw=3:"
              f"bordercolor=black@0.8:x=(w-text_w)/2:y=190:box=1:boxcolor=0x1a0a2e@0.55:boxborderw=22,format=yuv420p[v]")
    fc.append(f"[{n}:a]adelay=400|400,apad=whole_dur={d:.3f},afade=t=out:st={d - 0.5:.3f}:d=0.5[a]")
    clip = clips / f"{sid}.mp4"
    t = time.time()
    sh("ffmpeg", "-y", "-v", "error", *ins, "-i", mp3, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
       "-t", f"{d:.3f}", "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-r", str(FPS),
       "-c:a", "aac", "-b:a", "160k", "-ar", "44100", clip, timeout=1800)
    print(f"clip {sid}: {d:.1f}s rendered in {time.time() - t:.0f}s", flush=True)
    return clip


def assemble(out: Path, clips, style):
    lst = out / "clips_rig" / "list.txt"
    lst.write_text("".join(f"file '{c.as_posix()}'\n" for c in clips), encoding="utf-8")
    final = out / "final.mp4"
    sh("ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-movflags", "+faststart", final)
    sh("ffmpeg", "-y", "-v", "error", "-ss", "5", "-i", clips[3], "-frames:v", "1", "-q:v", "3", out / "thumb.jpg")
    dur = probe_duration(final)
    meta_p = out / "meta.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.is_file() else {}
    tags = ["#shorts", "#ramayana", "#hanuman", "#hinduism", "#mythology"] + \
           (["#folkart", "#madhubani"] if style == "madhubani" else ["#animation", "#2danimation"])
    meta.update({"title": "Why Hanuman carried a whole mountain", "topic": "Hanuman and the Sanjeevani",
                 "description": "Lakshmana is dying and only one herb can save him. Hanuman cannot tell which one it is, "
                                "so he brings the whole mountain.\n\n" + " ".join(tags),
                 "hashtags": tags, "style": style,
                 "category": "education", "format": "short", "duration": round(dur, 2), "voice": VOICE,
                 "generator": "myth-rig (Meta AI cutouts + edge-tts + ffmpeg 2D rig)",
                 "scenes": [{k: s[k] for k in ("id", "caption", "narration")} for s in SCENES]})
    meta_p.write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"final: {final}  {dur:.1f}s")


def main():
    global CUR
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--style", choices=sorted(STYLES), default="madhubani")
    ap.add_argument("--redo", nargs="*", help="repaint: s2 (whole scene) or s5:birds / s5:bg (one plate)")
    ap.add_argument("--scenes", nargs="*", help="render only these scenes (no final assembly)")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2),
                    help="scenes rendered in parallel (ffmpeg filter graphs are single-threaded)")
    a = ap.parse_args()
    CUR = STYLES[a.style]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    make_assets(out, a.redo)
    make_voice(out)
    todo = [(i, s) for i, s in enumerate(SCENES) if not a.scenes or s["id"] in a.scenes]
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, min(a.jobs, len(todo) or 1))) as ex:
        futs = [ex.submit(render_scene, out, i, s, RIG[s["id"]]) for i, s in todo]
        for f in futs:
            f.result()
    print(f"rendered {len(todo)} scenes in {time.time() - t0:.0f}s", flush=True)
    clips = [out / "clips_rig" / f"{s['id']}.mp4" for s in SCENES]
    if all(c.is_file() for c in clips):
        old = out / "final.mp4"
        if old.is_file() and not (out / "final_kenburns.mp4").is_file():
            old.rename(out / "final_kenburns.mp4")
        assemble(out, clips, a.style)


if __name__ == "__main__":
    main()
