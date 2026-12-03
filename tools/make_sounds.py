#!/usr/bin/env python3
"""
Synthesizes the Lowkey sounds: soft, short and low, so they pace a round without drawing attention. Nothing is read
from disk and the random parts use fixed seeds, so two runs give identical files.

    src/sounds/knock.snd     a soft wooden knock: lift (and each quick lift)
    src/sounds/release.snd   a lighter, higher tick: let go
    src/sounds/tick.snd      a tiny tick: the get-ready count, and each second if that setting is on
    src/sounds/done.snd      a calm two-note chime: the round is done
    src/sounds/nudge.snd     three soft rising notes: a reminder
    tools/sounds/*.wav       the same sounds as WAV files, to listen to on a computer (not committed)

A .snd file is what the BUSY Bar plays: raw 16-bit little-endian mono PCM at 44.1 kHz, no header (the firmware's
scripts/audio.py makes the same from an mp3).

    python3 tools/make_sounds.py    (from the app folder; no packages needed)
"""

import math
import random
import struct
import wave
from pathlib import Path

RATE = 44100
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "sounds"
PREVIEW = ROOT / "tools" / "sounds"


def silence(seconds):
    return [0.0] * int(seconds * RATE)


def add(buf, at, part, gain=1.0):
    """Mixes part into buf from `at` seconds on, growing buf if needed."""
    start = int(at * RATE)
    if len(buf) < start + len(part):
        buf.extend([0.0] * (start + len(part) - len(buf)))
    for i, v in enumerate(part):
        buf[start + i] += v * gain
    return buf


def ring(partials, seconds, tremolo=None):
    """Decaying sine partials: (frequency Hz, amplitude, decay time constant s). tremolo: (start Hz, end Hz, depth)."""
    n = int(seconds * RATE)
    out = []
    phase_t = 0.0
    for i in range(n):
        t = i / RATE
        v = sum(a * math.exp(-t / tau) * math.sin(2 * math.pi * f * t) for f, a, tau in partials)
        if tremolo:
            f0, f1, depth = tremolo
            phase_t += 2 * math.pi * (f0 + (f1 - f0) * t / seconds) / RATE
            v *= 1 - depth * (0.5 + 0.5 * math.sin(phase_t))
        # A 2 ms fade-in keeps the start from clicking.
        out.append(v * min(1.0, t / 0.002))
    return out


def click(rng, seconds=0.004, tone=None, tau=0.0015):
    """A short noise burst, optionally tinted by a resonance (Hz)."""
    n = int(seconds * RATE)
    out = []
    for i in range(n):
        t = i / RATE
        v = rng.uniform(-1, 1)
        if tone:
            v = 0.5 * v + math.sin(2 * math.pi * tone * t)
        out.append(v * math.exp(-t / tau))
    return out


def lowpass(buf, amount):
    """One-pole low-pass: amount 0..1, higher keeps more highs."""
    out, y = [], 0.0
    for v in buf:
        y += amount * (v - y)
        out.append(y)
    return out


def finish(buf, peak=0.92, tail=0.01):
    """Normalizes to `peak` of full scale and fades the last `tail` seconds."""
    top = max(abs(v) for v in buf) or 1.0
    n = len(buf)
    fade = int(tail * RATE)
    return [v / top * peak * (min(1.0, (n - 1 - i) / fade) if fade else 1.0) for i, v in enumerate(buf)]


# ------------------------------------------------------------------------------------------------- the sounds

def knock():
    rng = random.Random(1)
    buf = silence(0.16)
    # A muffled knock on wood: a low body, a little hollow mid, a touch of noise for the contact.
    add(buf, 0.0, ring([(190, 0.9, 0.03), (410, 0.45, 0.018), (930, 0.15, 0.008)], 0.16))
    add(buf, 0.0, click(rng, 0.004, tau=0.0012), 0.25)
    return finish(lowpass(buf, 0.35), peak=0.8)


def release():
    rng = random.Random(2)
    buf = silence(0.1)
    add(buf, 0.0, ring([(640, 0.6, 0.014), (1420, 0.25, 0.007)], 0.1))
    add(buf, 0.0, click(rng, 0.003, tau=0.001), 0.15)
    return finish(lowpass(buf, 0.5), peak=0.5)


def tick():
    buf = silence(0.05)
    add(buf, 0.0, ring([(1500, 0.6, 0.006), (3020, 0.2, 0.003)], 0.05))
    return finish(buf, peak=0.35)


def bell(freq, seconds, tau):
    return ring([(freq, 0.7, tau), (freq * 2, 0.2, tau * 0.5), (freq * 3, 0.06, tau * 0.3)], seconds)


def done():
    buf = silence(1.1)
    # G4 then D5: an open fifth, settled and quiet.
    add(buf, 0.0, bell(392.0, 0.8, 0.35), 0.8)
    add(buf, 0.2, bell(587.3, 0.9, 0.4), 1.0)
    return finish(buf, peak=0.6, tail=0.08)


def nudge():
    buf = silence(1.0)
    for i, f in enumerate((523.3, 659.3, 784.0)):
        add(buf, i * 0.16, bell(f, 0.6, 0.22), 0.8 + i * 0.1)
    return finish(buf, peak=0.6, tail=0.06)


SOUNDS = {"knock": knock, "release": release, "tick": tick, "done": done, "nudge": nudge}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    PREVIEW.mkdir(parents=True, exist_ok=True)
    for name, make in SOUNDS.items():
        samples = make()
        pcm = b"".join(struct.pack("<h", max(-32767, min(32767, int(v * 32767)))) for v in samples)
        (OUT / f"{name}.snd").write_bytes(pcm)
        with wave.open(str(PREVIEW / f"{name}.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm)
        print(f"{name}.snd  {len(samples) / RATE:.2f} s  {len(pcm) // 1024} KiB")


if __name__ == "__main__":
    main()
