r"""Paint sample frames (full scenes, cel style) with Meta AI and build a numbered contact sheet.

    python examples\frames.py --out E:\Projects\video-skill-run\frames\round1
"""
import argparse, sys, time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

EX = Path(__file__).resolve().parent
sys.path.insert(0, str(EX.parent / ".venv" / "Lib" / "site-packages"))
sys.path.insert(0, str(EX))
from myth_reel import Painter, download  # noqa: E402

CEL = ("modern 2D animated feature film still, lineless flat cel-shaded shapes with soft gouache texture and fine "
       "speckled grain, no black outlines, angular stylised faces with expressive closed or almond eyes, warm palette of "
       "coral, peach, saffron and burnt orange with teal and deep plum for shadows and night, soft cinematic light, "
       "edge-to-edge composition with no frame, vertical portrait 9:16, no text, no watermark")

FRAMES = {
    "ganesha": "Little Ganesha with a baby elephant head sits in Parvati's lap in a mountain garden at dawn, Parvati "
               "smiling with closed eyes, marigolds and a small mouse at their feet",
    "krishna_kaliya": "Lineless flat cel-shaded cartoon: young Krishna with blue skin and a peacock feather dances on "
                      "the many hoods of the giant serpent Kaliya in the dark teal river Yamuna at night, playing his "
                      "flute, moonlit water splashing, simple flat shapes, no realism",
    "neelkanth": "Shiva with ash-grey skin and a crescent moon drinks the swirling dark poison from the churning ocean, "
                 "his throat turning deep blue, Parvati holding his neck, devas and asuras watching in the background",
    "hanuman_lanka": "Hanuman with a rose-pink face flies over the golden city of Lanka at night, his burning tail "
                     "trailing a river of fire across the rooftops, orange flames against a plum sky",
    "gita": "Krishna as charioteer and Arjuna with his bow on a golden chariot between two vast armies at sunrise on "
            "the field of Kurukshetra, Arjuna lowering his bow in doubt, dust and saffron light",
    "narasimha": "Narasimha, a lion-headed god with a fiery golden mane, bursts out of a cracked stone pillar at twilight "
                 "in a palace hall, the boy Prahlada kneeling calmly with folded hands in front",
    "ganga": "Shiva standing on a Himalayan peak catches the river Ganga falling from the sky in his matted hair, the "
             "water flowing gently out as a stream while king Bhagiratha prays below, teal water and saffron sky",
    "rama_bow": "Prince Rama with teal-blue skin, black topknot and saffron crown lifts and breaks the enormous bow of "
                "Shiva in Janaka's court, the bow snapping with a flash of light, Sita watching with a garland",
}


def sheet(out: Path, names):
    tiles = []
    font = ImageFont.truetype("C:/Windows/Fonts/seguibl.ttf", 54)
    for n, name in enumerate(names, 1):
        p = out / f"{name}.jpg"
        if not p.is_file():
            continue
        im = Image.open(p).convert("RGB")
        im.thumbnail((540, 960))
        d = ImageDraw.Draw(im)
        label = f"{n}  {name}"
        d.rectangle([0, 0, im.width, 80], fill=(26, 10, 46))
        d.text((18, 10), label, font=font, fill="white")
        tiles.append(im)
    cols = 4
    rows = (len(tiles) + cols - 1) // cols
    grid = Image.new("RGB", (cols * 550, rows * 970), (20, 20, 20))
    for k, im in enumerate(tiles):
        grid.paste(im, ((k % cols) * 550 + 5, (k // cols) * 970 + 5))
    dest = out / "sheet.jpg"
    grid.save(dest, quality=88)
    return dest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", nargs="*", help="frame names to (re)paint")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    names = [n for n in FRAMES if not a.only or n in a.only]
    todo = [n for n in names if a.only or not (out / f"{n}.jpg").is_file()]
    if todo:
        painter = Painter()
        try:
            for n in todo:
                t = time.time()
                for attempt in (1, 2):
                    try:
                        img = painter.paint(f"{FRAMES[n]}. {CEL}")
                        download(img["s"], out / f"{n}.jpg")
                        print(f"{n}: {img['w']}x{img['h']} in {time.time() - t:.0f}s", flush=True)
                        break
                    except Exception as e:
                        print(f"{n}: attempt {attempt} failed: {e}", file=sys.stderr, flush=True)
                        if attempt == 2:
                            raise
        finally:
            painter.close()
    print("sheet:", sheet(out, list(FRAMES)))


if __name__ == "__main__":
    main()
