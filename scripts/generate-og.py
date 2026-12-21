#!/usr/bin/env python3
"""Generate VoxShot OG image (1200x630) matching SnapShot's dark/green shell."""
from pathlib import Path
import math
import random

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "frontend" / "public" / "opengraph.png"
W, H = 1200, 630
BG = (13, 13, 13)
CARD = (20, 26, 21)
BORDER = (38, 56, 43)
GREEN = (45, 160, 82)
BRIGHT = (34, 197, 94)
TEXT = (235, 235, 235)
MUTED = (140, 155, 145)

FONT_DIRS = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/liberation"]


def font(name, size):
    for d in FONT_DIRS:
        p = Path(d) / name
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)

# Card frame like the Playground card
d.rounded_rectangle([56, 56, W - 56, H - 56], radius=24, fill=CARD, outline=BORDER, width=2)

# Icon box with waveform bars
d.rounded_rectangle([104, 104, 196, 196], radius=16, fill=(24, 38, 28), outline=(52, 92, 62), width=2)
random.seed(7)
for i in range(5):
    x = 126 + i * 14
    h = [34, 56, 76, 50, 30][i]
    d.line([(x, 150 - h // 2), (x, 150 + h // 2)], fill=BRIGHT, width=7)

mono_bold = font("DejaVuSansMono-Bold.ttf", 92)
mono = font("DejaVuSansMono.ttf", 30)
sans = font("DejaVuSans.ttf", 38)
sans_small = font("DejaVuSans.ttf", 30)

d.text((228, 104), "VoxShot", font=mono_bold, fill=GREEN)
d.text((232, 208), "BY WOLVAREX", font=mono, fill=MUTED)

d.text((104, 300), "Voice Clone & Transcription API", font=sans, fill=TEXT)
d.text((104, 362), "Clone a voice from a short sample. Turn text into speech.", font=sans_small, fill=MUTED)
d.text((104, 404), "Transcribe audio back to text.", font=sans_small, fill=MUTED)

# Waveform strip
base_y = 482
for i in range(72):
    x = 104 + i * 14
    h = int(10 + 42 * abs(math.sin(i * 0.55)) * (0.45 + 0.55 * abs(math.sin(i * 0.13))))
    col = BRIGHT if i % 6 else GREEN
    d.line([(x, base_y - h // 2), (x, base_y + h // 2)], fill=col, width=6)

d.text((104, H - 108), "voxshot.xwolf.space", font=mono, fill=MUTED)
creator = "Creator: Silent Wolf"
tw = d.textlength(creator, font=mono)
d.text((W - 104 - tw, H - 108), creator, font=mono, fill=MUTED)

OUT.parent.mkdir(parents=True, exist_ok=True)
img.save(OUT, optimize=True)
print(f"wrote {OUT} {OUT.stat().st_size} bytes")
