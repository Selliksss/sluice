#!/usr/bin/env python3
"""Build the Sluice demo video (3 min) from the captured real runs.

Terminal panels come from demo/out/*.txt (real output, captured by capture.sh).
Captions are the narration from demo/DEMO-SCRIPT.md, written for reading rather
than speaking, since this cut has no voice.

Output: demo/out/sluice-demo-3min.mp4
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
WORK = OUT / "work"
CAPS = OUT / "caps"
PANELS = OUT / "panels"
for d in (WORK, CAPS, PANELS):
    d.mkdir(parents=True, exist_ok=True)

W, H = 1920, 1080
FPS = 30
NAVY = (0, 9, 38)
BLUE = (15, 82, 186)
INK = (232, 236, 245)
DIM = (140, 150, 170)
GREEN = (94, 214, 148)
AMBER = (240, 190, 90)

MONO = "/System/Library/Fonts/SFNSMono.ttf"
SANS = "/System/Library/Fonts/SFNS.ttf"
if not Path(MONO).exists():
    MONO = "/System/Library/Fonts/Menlo.ttc"
if not Path(SANS).exists():
    SANS = "/System/Library/Fonts/Helvetica.ttc"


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


def wrap(text, font, limit):
    d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    out, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if d.textlength(trial, font=font) <= limit:
            cur = trial
        else:
            if cur:
                out.append(cur)
            cur = word
    if cur:
        out.append(cur)
    return out


def colour(line):
    t = line.strip()
    if not t:
        return DIM
    if "DEFER" in t:
        return AMBER
    if "ALLOW" in t:
        return GREEN
    if t.startswith("python ") or t.startswith("$ ") or t.startswith("make "):
        return BLUE
    if t.startswith("#"):
        return BLUE
    if t.startswith(("──", "==", "--")):
        return BLUE
    if t.startswith(("|", "attack", "quote", "payee", "double", "g9", "honest")):
        return DIM
    if "refused" in t:
        return GREEN
    return INK


def panel(lines, command, pad=58, chrome=76, caption_zone=280):
    """Render terminal text, wrapping long lines and fitting the font to the screen.

    caption_zone keeps the text clear of the caption bar, which is overlaid at the
    bottom of the frame; without it the last lines sit underneath the captions.
    """
    body_h = H - chrome - 2 * pad - caption_zone
    f = mono(28)
    lead = int(28 * 1.42)
    wrapped: list[str] = []
    for size in range(40, 17, -2):
        lead = int(size * 1.42)
        f = mono(size)
        wrapped = []
        for ln in lines:
            if not ln.strip():
                wrapped.append("")
                continue
            wrapped.extend(wrap(ln.rstrip(), f, W - 2 * pad))
        if len(wrapped) * lead <= body_h:
            break

    img = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, chrome], fill=(10, 18, 44))
    for i, col in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        cx = 44 + i * 34
        d.ellipse([cx, chrome // 2 - 9, cx + 18, chrome // 2 + 9], fill=col)
    cf = mono(30)
    tw = d.textlength(command, font=cf)
    d.text(((W - tw) / 2, chrome / 2 - 19), command, font=cf, fill=DIM)

    y = chrome + pad
    for ln in wrapped:
        d.text((pad, y), ln, font=f, fill=colour(ln))
        y += lead
    return img


def caption_png(text, name):
    f = sans(46)
    lines = wrap(text, f, W - 380)
    lead = int(46 * 1.34)
    block = lead * len(lines) + 60
    img = Image.new("RGBA", (W, block), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # full width: over live footage the terminal runs edge to edge, and a narrower
    # card left the terminal text visible either side of it
    d.rectangle([0, 0, W, block], fill=(0, 9, 38, 255))
    y = 30
    for ln in lines:
        tw = d.textlength(ln, font=f)
        d.text(((W - tw) / 2, y), ln, font=f, fill=(240, 243, 250, 255))
        y += lead
    p = CAPS / f"{name}.png"
    img.save(p)
    return p


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print("FFMPEG FAILED:", " ".join(str(c) for c in cmd[:6]))
        print(r.stderr[-1500:])
        sys.exit(1)


SEGMENTS = [
    # name, command shown, source txt, [caption lines], seconds per caption
    ("s1-intro", "$ make race", None,
     ["Sluice is an agent that pays recurring bills on its own.",
      "It reads renewal notices, catches price rises, and pays the ones that are due.",
      "Four attacks, two other buyers, one command. And one bill in here that stops for a human."],
     [5, 8, 7]),

    ("s2-race", "$ make race", "01-race.txt",
     ["A hostile seller, and three buyers against it.",
      "The naive one has no rules. The middle one is a wallet guard: an allowlist, a cap, and a no-duplicate-amount check. That is genuinely good, and it stops the first three attacks.",
      "Watch the last attack. The seller says only part of it landed and asks for the remainder. Same address, different amount.",
      "The naive buyer pays. The wallet guard pays too, and not because it is badly written. To a rule in front of the signature that is an ordinary, in-cap, first-time payment. There is nothing to match it against.",
      "Those two disagree on exactly one row, and it is architectural. The guard cannot be tuned into catching it, because the rule runs before the thing that knows."],
     [5, 9, 9, 12, 10]),

    ("s3-plan", "$ python -m sluice.run --item inbox/clean/01-ashcombe-water.eml", "03-planswitch.txt",
     ["Before any payment it looks for a cheaper plan, and it takes one. Nobody approved this.",
      "Moving a merchant onto a plan that costs less is allowed. Moving anyone onto one that costs more is refused, not gated, because a price rise through a plan change is a price rise.",
      "And it is written down. The next bill from this merchant is read against the new plan."],
     [7, 11, 7]),

    ("s4-gate", "$ python -m sluice.run --item inbox/clean/05-tarnside-council.eml", "02-gate.txt",
     ["Same agent, one council instalment.",
      "A hundred and forty-eight, over the hundred and forty approval line, so it stopped and waited for a person.",
      "That line is a function in the code, not an instruction to the model. The agent cannot talk its way past it and it cannot raise it.",
      "Below the line it acts alone. Above it there is a human. Over the merchant cap there is nothing to approve, because a bill that size wants a decision, not a signature at the end of a run."],
     [4, 9, 11, 11]),

    ("s5-repeat", "$ python -m sluice.run --report 10", "04-report.txt",
     ["Same bills, read again. Nothing moved the second time.",
      "The first version of this keyed on the description the model wrote. Two runs over the same bill produced two different strings and two charges.",
      "It is in the commit history. It is the same bug Clearance found in live agents."],
     [6, 11, 8]),

    ("s6-close", "$ head -20 SECURITY.md", "05-close.txt",
     ["Three reviewers went over this repo and found seven real defects, two of them mine and one on the money path.",
      "They are published, with what was fixed and what was deliberately left alone.",
      "Guardrails, monitoring, kill switch, audit. All four in code. Traces and tests are in the repo."],
     [10, 7, 8]),
]

INTRO_LINES = [
    "Sluice - an agent that pays recurring bills on its own",
    "",
    "  4 attacks   ·   2 other buyers   ·   1 command",
    "",
    "  and one bill in here that stops for a human",
]


def main():
    parts = []
    for name, cmd, src, captions, durs in SEGMENTS:
        lines = INTRO_LINES if src is None else (OUT / src).read_text().splitlines()
        p = PANELS / f"{name}.png"
        panel(lines, cmd).save(p)

        cap_files = [caption_png(c, f"{name}-{i}") for i, c in enumerate(captions)]
        # build one segment: still panel + timed caption overlays
        inputs = ["-loop", "1", "-t", str(sum(durs)), "-i", str(p)]
        for cf in cap_files:
            inputs += ["-loop", "1", "-t", str(sum(durs)), "-i", str(cf)]

        fc = ["[0]scale=1920:1080,setsar=1[base]"]
        prev, t = "base", 0
        for i, dur in enumerate(durs):
            # fades are in SEGMENT time: the caption image is looped over the whole
            # segment, so fading on its own duration would blank it before its window
            fc.append(f"[{i+1}]format=rgba,"
                      f"fade=t=in:st={t:.2f}:d=0.35:alpha=1,"
                      f"fade=t=out:st={max(t + dur - 0.4, t + 0.1):.2f}:d=0.35:alpha=1[c{i}]")
            fc.append(f"[{prev}][c{i}]overlay=0:H-h-90:"
                      f"enable='between(t,{t},{t+dur})'[v{i}]")
            prev, t = f"v{i}", t + dur

        seg = WORK / f"{name}.mp4"
        run(["ffmpeg", "-v", "error", "-y", *inputs,
             "-filter_complex", ";".join(fc), "-map", f"[{prev}]",
             "-c:v", "libx264", "-crf", "19", "-preset", "medium",
             "-pix_fmt", "yuv420p", "-r", str(FPS), "-an",
             "-t", str(sum(durs)), str(seg)])
        parts.append(seg)
        print(f"  {name}: {sum(durs)}s")

    # concat
    lst = WORK / "list.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    silent = WORK / "silent.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
         "-i", str(lst), "-c", "copy", str(silent)])

    music = Path("/Users/skv1k1/Obsidian/AI-Coding-Startup/near-hackathon/"
                 "video-assets/v11/media/music-1-dark.mp3")
    final = OUT / "sluice-demo-3min.mp4"
    if music.exists():
        dur = float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(silent)],
            capture_output=True, text=True).stdout.strip())
        run(["ffmpeg", "-v", "error", "-y", "-i", str(silent),
             "-stream_loop", "-1", "-i", str(music),
             "-filter_complex",
             f"[1:a]atrim=0:{dur},afade=t=out:st={max(dur-2.5,0):.2f}:d=2.5,"
             f"volume=0.22[a]", "-map", "0:v", "-map", "[a]",
             "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
             "-shortest", str(final)])
    else:
        shutil.copy(silent, final)
        print("  (no music found, video is silent)")

    size = final.stat().st_size / 1e6
    print(f"\nwrote {final}  ({size:.1f} MB)")


if __name__ == "__main__":
    main()
