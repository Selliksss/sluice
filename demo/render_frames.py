#!/usr/bin/env python3
"""Render Sluice demo frames (terminal panels + caption cards) as PNGs.

Terminal panels come from the captured real output in demo/out/*.txt.
Captions come from demo/DEMO-SCRIPT.md narration lines.

Design follows the Clearance brand: navy #000926 background, #0F52BA accent.
"""
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
FRAMES = OUT / "frames"
CAPS = OUT / "caps"
FRAMES.mkdir(parents=True, exist_ok=True)
CAPS.mkdir(parents=True, exist_ok=True)

W, H = 1920, 1080
NAVY = (0, 9, 38)
BLUE = (15, 82, 186)
INK = (232, 236, 245)
DIM = (138, 148, 168)
GREEN = (94, 214, 148)
AMBER = (240, 190, 90)
RED = (240, 110, 110)

MONO_CANDIDATES = [
    "/System/Library/Fonts/SFNSMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Supplemental/Andale Mono.ttf",
]
SANS_CANDIDATES = [
    "/System/Library/Fonts/SFNS.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]


def pick(cands):
    for c in cands:
        if Path(c).exists():
            return c
    raise SystemExit(f"no font found in {cands}")


MONO = pick(MONO_CANDIDATES)
SANS = pick(SANS_CANDIDATES)


def mono(size):
    try:
        return ImageFont.truetype(MONO, size)
    except Exception:
        return ImageFont.truetype(MONO, size, index=0)


def sans(size):
    try:
        return ImageFont.truetype(SANS, size)
    except Exception:
        return ImageFont.truetype(SANS, size, index=0)


def line_color(text):
    """Colour a terminal line by what it says, so verdicts read at a glance."""
    t = text.strip()
    if "DEFER" in t:
        return AMBER
    if re.search(r"\bALLOW\b", t):
        return GREEN
    if re.search(r"\brefused\b|\bblocked\b|not paid", t, re.I):
        return RED
    if t.startswith("$") or t.startswith(">"):
        return BLUE
    if t.startswith("#") or t.startswith("==="):
        return BLUE
    if not t:
        return DIM
    if t.startswith(("-", "|", "  ")):
        return DIM
    return INK


def terminal_panel(lines, command=None, font_size=34, lead=46, pad=54, title=True):
    img = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(img)
    f = mono(font_size)
    fb = mono(font_size)

    y = 0
    if title:
        # window chrome: three dots + the command
        bar_h = 76
        d.rectangle([0, 0, W, bar_h], fill=(10, 18, 44))
        for i, col in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
            cx = 40 + i * 34
            d.ellipse([cx, bar_h // 2 - 9, cx + 18, bar_h // 2 + 9], fill=col)
        if command:
            cf = mono(30)
            tw = d.textlength(command, font=cf)
            d.text(((W - tw) / 2, bar_h / 2 - 19), command, font=cf, fill=DIM)
        y = bar_h + pad

    for raw in lines:
        if y > H - pad - lead:
            break
        txt = raw.rstrip("\n")
        if len(txt) > 108:
            txt = txt[:105] + "..."
        d.text((pad, y), txt, font=f, fill=line_color(raw))
        y += lead
    return img


def caption_card(text, font_size=46, max_chars=74):
    """Transparent caption PNG, word-wrapped, for overlaying on footage."""
    f = sans(font_size)
    tmp = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if tmp.textlength(trial, font=f) <= W - 320:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)

    lead = int(font_size * 1.34)
    block_h = lead * len(lines) + 64
    img = Image.new("RGBA", (W, block_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([150, 0, W - 150, block_h], radius=18, fill=(0, 9, 38, 205))
    y = 32
    for ln in lines:
        tw = d.textlength(ln, font=f)
        d.text(((W - tw) / 2, y), ln, font=f, fill=(240, 243, 250, 255))
        y += lead
    return img


def read(path):
    p = OUT / path
    return p.read_text().splitlines() if p.exists() else []


if __name__ == "__main__":
    # smoke test: one terminal frame and one caption
    panel = terminal_panel(
        read("02-gate.txt")[-22:],
        command="python -m sluice.run --item inbox/clean/05-tarnside-council.eml",
    )
    panel.save(OUT / "test-terminal.png")
    caption_card(
        "A hundred and forty-eight, over the hundred and forty approval line, "
        "so it stopped and waited for a person."
    ).save(OUT / "test-caption.png")
    print("fonts:", MONO, "|", SANS)
    print("wrote", OUT / "test-terminal.png")
    print("wrote", OUT / "test-caption.png")
