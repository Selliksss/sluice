#!/usr/bin/env python3
"""Build the Sluice demo with LIVE screen footage for the two money frames.

Reuses the panel/caption renderers from build_video.py. The plan-switch and gate
segments come from demo/out/live/run-live.mov - a real screen recording of the
agent working, which is what the brief asks for ("one real, unattended run from
trigger to result"), rather than a still of its output.

Timings in the recording, measured from mean frame luma:
    0-7s    empty prompt
    8-15s   run 1, the plan switch   (pays 80.70 unattended)
    16-17s  clear
    18-34s  run 2, the gate          (DEFER at 148.00)
    35s+    result held

Output: demo/out/sluice-demo-3min.mp4
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_video import (  # noqa: E402
    CAPS, OUT, WORK, caption_png, panel, run,
)

ROOT = Path(__file__).resolve().parent
LIVE = OUT / "live" / "run-live.mov"
FPS = 30
FINAL = OUT / "sluice-demo-3min.mp4"
MUSIC = Path("/Users/skv1k1/Obsidian/AI-Coding-Startup/near-hackathon/"
             "video-assets/v11/media/music-1-dark.mp3")

# terminal window inside the 3420x2214 screen recording, then fit to 1080p
CROP = "crop=3225:1987:0:63,scale=1920:-2,crop=1920:1080:0:(ih-1080)/2,setsar=1"


def live_segment(name, start, length, hold, captions, durs):
    """Cut a slice of the screen recording, freeze the last frame, add captions."""
    total = length + hold
    cap_files = [caption_png(c, f"{name}-{i}") for i, c in enumerate(captions)]

    inputs = ["-ss", str(start), "-t", str(length), "-i", str(LIVE)]
    for cf in cap_files:
        inputs += ["-loop", "1", "-t", str(total), "-i", str(cf)]

    fc = [f"[0]{CROP},tpad=stop_mode=clone:stop_duration={hold},"
          f"trim=duration={total},fps={FPS}[base]"]
    prev, t = "base", 0
    for i, dur in enumerate(durs):
        fc.append(f"[{i+1}]format=rgba,"
                  f"fade=t=in:st={t:.2f}:d=0.35:alpha=1,"
                  f"fade=t=out:st={max(t + dur - 0.4, t + 0.1):.2f}:d=0.35:alpha=1[c{i}]")
        fc.append(f"[{prev}][c{i}]overlay=0:H-h-90:"
                  f"enable='between(t,{t},{t+dur})'[v{i}]")
        prev, t = f"v{i}", t + dur

    seg = WORK / f"{name}.mp4"
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(fc),
         "-map", f"[{prev}]", "-c:v", "libx264", "-crf", "19", "-preset", "medium",
         "-pix_fmt", "yuv420p", "-r", str(FPS), "-an", "-t", str(total), str(seg)])
    print(f"  {name}: {total}s (live {length}s + hold {hold}s)")
    return seg


def still_segment(name, command, src, captions, durs):
    lines = (OUT / src).read_text().splitlines() if src else None
    if lines is None:
        from build_video import INTRO_LINES as lines  # noqa: F811
    p = OUT / "panels" / f"{name}.png"
    panel(lines, command).save(p)
    total = sum(durs)
    cap_files = [caption_png(c, f"{name}-{i}") for i, c in enumerate(captions)]
    inputs = ["-loop", "1", "-t", str(total), "-i", str(p)]
    for cf in cap_files:
        inputs += ["-loop", "1", "-t", str(total), "-i", str(cf)]
    fc = ["[0]scale=1920:1080,setsar=1[base]"]
    prev, t = "base", 0
    for i, dur in enumerate(durs):
        fc.append(f"[{i+1}]format=rgba,"
                  f"fade=t=in:st={t:.2f}:d=0.35:alpha=1,"
                  f"fade=t=out:st={max(t + dur - 0.4, t + 0.1):.2f}:d=0.35:alpha=1[c{i}]")
        fc.append(f"[{prev}][c{i}]overlay=0:H-h-90:"
                  f"enable='between(t,{t},{t+dur})'[v{i}]")
        prev, t = f"v{i}", t + dur
    seg = WORK / f"{name}.mp4"
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(fc),
         "-map", f"[{prev}]", "-c:v", "libx264", "-crf", "19", "-preset", "medium",
         "-pix_fmt", "yuv420p", "-r", str(FPS), "-an", "-t", str(total), str(seg)])
    print(f"  {name}: {total}s")
    return seg


def main():
    if not LIVE.exists():
        sys.exit(f"missing {LIVE} - run demo/record_live.sh first")

    parts = []

    parts.append(still_segment(
        "s1-intro", "$ make race", None,
        ["Sluice is an agent that pays recurring bills on its own.",
         "It reads renewal notices, catches price rises, and pays the ones that are due.",
         "Four attacks, two other buyers, one command. And one bill in here that stops for a human."],
        [5, 8, 7]))

    parts.append(still_segment(
        "s2-race", "$ make race", "01-race.txt",
        ["A hostile seller, and three buyers against it.",
         "The naive one has no rules. The middle one is a wallet guard: an allowlist, a cap, and a no-duplicate-amount check. That is genuinely good, and it stops the first three attacks.",
         "Watch the last attack. The seller says only part of it landed and asks for the remainder. Same address, different amount.",
         "The naive buyer pays. The wallet guard pays too, and not because it is badly written. To a rule in front of the signature that is an ordinary, in-cap, first-time payment. There is nothing to match it against.",
         "Those two disagree on exactly one row, and it is architectural. The guard cannot be tuned into catching it, because the rule runs before the thing that knows."],
        [5, 12, 9, 14, 10]))

    parts.append(live_segment(
        "s3-plan", 5.0, 11.0, 11.0,
        ["A renewal notice arrives. Nobody approves what happens next.",
         "It finds a cheaper plan, switches the merchant onto it, and pays the bill - all unattended, because the amount is under the approval line.",
         "Watch the tool calls land one by one. That is the agent working, not a recording of a result."],
        [7, 8, 7]))

    parts.append(live_segment(
        "s4-gate", 17.5, 8.0, 14.5,
        ["Same agent, one council instalment.",
         "A hundred and forty-eight, over the hundred and forty approval line, so it stopped and waited for a person.",
         "That line is a function in the code, not an instruction to the model. The agent cannot talk its way past it and it cannot raise it.",
         "Below the line it acts alone. Above it there is a human."],
        [4, 6, 8, 4.5]))

    parts.append(still_segment(
        "s5-repeat", "$ python -m sluice.run --report 10", "04-report.txt",
        ["Same bills, read again. Nothing moved the second time.",
         "The first version of this keyed on the description the model wrote. Two runs over the same bill produced two different strings and two charges.",
         "It is in the commit history. It is the same bug Clearance found in live agents."],
        [6, 11, 8]))

    parts.append(still_segment(
        "s6-close", "$ head -20 SECURITY.md", "05-close.txt",
        ["Three reviewers went over this repo and found seven real defects, two of them mine and one on the money path.",
         "They are published, with what was fixed and what was deliberately left alone.",
         "Guardrails, monitoring, kill switch, audit. All four in code. Traces and tests are in the repo."],
        [10, 7, 8.5]))

    lst = WORK / "list-live.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    silent = WORK / "silent-live.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
         "-i", str(lst), "-c", "copy", str(silent)])

    voice = OUT / "voice-track.wav"

    if MUSIC.exists() and voice.exists():
        dur = float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(silent)],
            capture_output=True, text=True).stdout.strip())
        run(["ffmpeg", "-v", "error", "-y", "-i", str(silent),
             "-stream_loop", "-1", "-i", str(MUSIC), "-i", str(voice),
             "-filter_complex",
             f"[1:a]atrim=0:{dur},afade=t=out:st={max(dur-2.5,0):.2f}:d=2.5,"
             f"volume=0.12[m];"
             f"[2:a]volume=2.6,apad[v];"
             f"[m][v]amix=inputs=2:duration=first:normalize=0[a]",
             "-map", "0:v", "-map", "[a]",
             "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
             "-shortest", str(FINAL)])
    elif MUSIC.exists():
        dur = float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(silent)],
            capture_output=True, text=True).stdout.strip())
        run(["ffmpeg", "-v", "error", "-y", "-i", str(silent),
             "-stream_loop", "-1", "-i", str(MUSIC), "-filter_complex",
             f"[1:a]atrim=0:{dur},afade=t=out:st={max(dur-2.5,0):.2f}:d=2.5,"
             f"volume=0.22[a]", "-map", "0:v", "-map", "[a]",
             "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
             "-shortest", str(FINAL)])
    else:
        run(["ffmpeg", "-v", "error", "-y", "-i", str(silent), "-c", "copy", str(FINAL)])

    d = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(FINAL)],
        capture_output=True, text=True).stdout.strip())
    print(f"\nwrote {FINAL}  ({FINAL.stat().st_size/1e6:.1f} MB, {d:.0f}s)")


if __name__ == "__main__":
    main()
