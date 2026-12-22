"""Can Meta AI paint a character on a flat magenta plate that ffmpeg chromakey can lift cleanly?"""
import sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from myth_reel import Painter, sh  # noqa: E402

OUT = Path(__file__).resolve().parent / "out" / "key"
OUT.mkdir(parents=True, exist_ok=True)

CHAR = ("Create an image: a single full-body figure of Hanuman leaping mid-air, mace in hand, cloth flying behind him, "
        "Indian Madhubani (Mithila) folk art style with bold black outlines and flat saffron, ochre, vermilion and indigo "
        "colours. The figure is isolated and centred on a completely flat, solid, uniform bright magenta background "
        "(#FF00FF), nothing else in the background, no border, no frame, no patterns, no text. Vertical portrait 9:16.")
BG = ("Create an image: an empty landscape with no people and no animals: night sky over the sea and snowy Himalayan peaks, "
      "stars and a crescent moon, Indian Madhubani (Mithila) folk art painting, bold black outlines, flat indigo, ochre "
      "and vermilion colours, decorative fish and lotus border, vertical portrait 9:16, no text, no watermark.")

p = Painter()
try:
    for name, prompt in (("char", CHAR), ("bg", BG)):
        t = time.time()
        best = p.paint(prompt)
        raw = OUT / f"{name}.bin"
        sh("curl.exe", "-sSL", "--fail", "-o", raw, best["s"], timeout=120)
        sh("ffmpeg", "-y", "-v", "error", "-i", raw, OUT / f"{name}.png")
        raw.unlink()
        print(f"{name}: {best['w']}x{best['h']} in {time.time()-t:.0f}s", flush=True)
finally:
    p.close()

# key the character and drop it over the plate + a grey card to inspect the matte
sh("ffmpeg", "-y", "-v", "error", "-i", OUT / "char.png",
   "-vf", "chromakey=0xFF00FF:0.22:0.08,despill=type=green:mix=0", OUT / "char_key.png")
sh("ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x808080:s=1152x2048", "-i", OUT / "char_key.png",
   "-filter_complex", "[0][1]overlay=0:0:format=auto", "-frames:v", "1", OUT / "on_grey.png")
sh("ffmpeg", "-y", "-v", "error", "-i", OUT / "bg.png", "-i", OUT / "char_key.png",
   "-filter_complex", "[0]scale=1152:2048[b];[1]scale=iw*0.7:-1[c];[b][c]overlay=(W-w)/2:(H-h)/2:format=auto",
   "-frames:v", "1", OUT / "composite.png")
sh("ffmpeg", "-y", "-v", "error", "-i", OUT / "char.png", "-i", OUT / "on_grey.png", "-i", OUT / "composite.png",
   "-filter_complex", "[0]scale=384:-2[a];[1]scale=384:-2[b];[2]scale=384:-2[c];[a][b][c]hstack=3", OUT / "strip.jpg")
print("strip:", OUT / "strip.jpg")
