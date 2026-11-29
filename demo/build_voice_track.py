#!/usr/bin/env python3
"""Lay the narration clips onto one track, each at its caption's start.

The caption windows are the authority on timing: the voice must begin when its
caption appears and finish before the next one does. Anything that does not fit
is reported rather than silently clipped.
"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
VOICE = OUT / "voice"
TRACK = OUT / "voice-track.wav"

# (caption ids, caption durations) per segment, in playback order.
SEGS = [
    (["s1-1", "s1-2", "s1-3"], [5, 8, 7]),
    (["s2-1", "s2-2", "s2-3", "s2-4", "s2-5"], [5, 12, 9, 14, 10]),
    (["s3-1", "s3-2", "s3-3"], [7, 8, 7]),
    (["s4-1", "s4-2", "s4-3", "s4-4"], [4, 6, 8, 4.5]),
    (["s5-1", "s5-2", "s5-3"], [6, 11, 8]),
    (["s6-1", "s6-2", "s6-3"], [10, 7, 8.5]),
]

TAIL = 1.2          # silence after the last caption
LEAD_IN = 0.0       # the voice starts with its caption; no slack to spend


def dur(path):
    return float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True).stdout.strip())


def main():
    problems = []
    inputs, filters, labels = [], [], []
    cursor = 0.0          # absolute time where the next caption starts
    idx = 0

    for caps, durs in SEGS:
        for name, slot in zip(caps, durs):
            clip = VOICE / f"{name}.mp3"
            if not clip.exists():
                sys.exit(f"missing {clip}")
            d = dur(clip)
            gap = cursor
            inputs += ["-i", str(clip)]
            filters.append(
                f"[{idx}:a]adelay={int(gap * 1000)}|{int(gap * 1000)},"
                f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a{idx}]")
            labels.append(f"[a{idx}]")
            if d + LEAD_IN > slot:
                problems.append(f"{name}: voice {d:.2f}s does not fit its {slot}s caption")
            cursor += slot
            idx += 1

    total = cursor + TAIL
    # Pad the mix out to the full running time with silence.
    filters.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{total:.2f}[sil]")
    labels.append("[sil]")
    mix = "".join(labels) + f"amix=inputs={len(labels)}:normalize=0:dropout_transition=0[out]"
    filters.append(mix)

    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(filters),
         "-map", "[out]", "-t", f"{total:.2f}", "-c:a", "pcm_s16le", str(TRACK)],
        check=True)

    print(f"wrote {TRACK}  ({dur(TRACK):.1f}s)")
    if problems:
        print("DOES NOT FIT:")
        for p in problems:
            print("  " + p)
    else:
        print("every line fits its caption window")


if __name__ == "__main__":
    main()
