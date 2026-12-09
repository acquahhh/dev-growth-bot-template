"""Background music for the TikTok videos.

If you put your own tracks (mp3/wav/m4a/ogg) in assets/music/, one is used per
video, in rotation. Only use music you have the rights to (e.g. tracks marked
free for commercial use). Otherwise the bot composes a short, original lo-fi
loop itself, different for every video, so there are never copyright issues.
"""
import random
import wave
from pathlib import Path

import numpy as np

from .state import ROOT

MUSIC_DIR = ROOT / "assets" / "music"
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".aac"}
SR = 44100

# Chord progressions as semitone offsets from the key's root (7th chords, lo-fi friendly).
PROGRESSIONS = [
    [[0, 4, 7, 11], [9, 12, 16, 19], [5, 9, 12, 16], [7, 11, 14, 17]],    # Imaj7 vi7 IVmaj7 V7
    [[9, 12, 16, 19], [5, 9, 12, 16], [0, 4, 7, 11], [7, 11, 14, 17]],    # vi7 IVmaj7 Imaj7 V
    [[2, 5, 9, 12], [7, 11, 14, 17], [0, 4, 7, 11], [0, 4, 7, 11]],       # ii7 V7 Imaj7
    [[5, 9, 12, 16], [4, 7, 11, 14], [2, 5, 9, 12], [0, 4, 7, 11]],       # IVmaj7 iii7 ii7 Imaj7
]


def user_track(index: int) -> Path | None:
    if not MUSIC_DIR.exists():
        return None
    tracks = sorted(p for p in MUSIC_DIR.iterdir() if p.suffix.lower() in AUDIO_EXT)
    return tracks[index % len(tracks)] if tracks else None


def _freq(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _env(n: int, attack: float, release: float) -> np.ndarray:
    e = np.ones(n)
    a, r = int(attack * SR), int(release * SR)
    if a:
        e[:a] = np.linspace(0, 1, a)
    if r:
        e[-r:] *= np.linspace(1, 0, r)
    return e


def compose(seconds: float, seed: int, out: Path) -> Path:
    """Writes an original lo-fi loop (keys, bass, soft drums, vinyl hiss) to a WAV file."""
    rng = random.Random(seed)
    bpm = rng.choice([72, 76, 80, 84, 88])
    beat = 60 / bpm
    bar = beat * 4
    root = 48 + rng.choice([0, 2, 3, 5, 7, 8, 10])   # C3..A#3
    prog = rng.choice(PROGRESSIONS)
    n = int((seconds + 1) * SR)
    t_all = np.arange(n) / SR
    mix = np.zeros(n)

    def add(sig, start):
        s = int(start * SR)
        if s >= n:
            return
        e = min(n, s + len(sig))
        mix[s:e] += sig[: e - s]

    bars = int(seconds / bar) + 2
    for b in range(bars):
        chord = prog[b % len(prog)]
        start = b * bar
        # electric-piano-ish chord: sine + soft 2nd harmonic, slight detune, long release
        length = int(bar * SR)
        t = np.arange(length) / SR
        sig = np.zeros(length)
        for k, iv in enumerate(chord):
            f = _freq(root + 12 + iv)
            sig += np.sin(2 * np.pi * f * t + k) * 0.6 + np.sin(2 * np.pi * 2.002 * f * t) * 0.12
        sig *= _env(length, 0.02, 0.6) * (0.55 + 0.45 * np.exp(-t * 1.2)) * 0.07
        add(sig, start)
        # bass: root on beats 1 and 3
        for beat_i in (0, 2):
            ln = int(beat * 1.6 * SR)
            tb = np.arange(ln) / SR
            f = _freq(root - 12 + chord[0] % 12)
            add(np.sin(2 * np.pi * f * tb) * _env(ln, 0.01, 0.3) * np.exp(-tb * 1.5) * 0.16, start + beat_i * beat)
        # drums: kick on 1 and the "and" of 3, snare-ish on 2 and 4, hats on 8ths
        for pos in (0, 2.5):
            ln = int(0.35 * SR)
            tk = np.arange(ln) / SR
            sweep = 2 * np.pi * (45 * tk + 60 * (1 - np.exp(-tk * 25)) / 25)
            add(np.sin(sweep) * np.exp(-tk * 9) * 0.5, start + pos * beat)
        for pos in (1, 3):
            ln = int(0.2 * SR)
            noise = np.random.default_rng(seed + b * 10 + pos).standard_normal(ln)
            noise = np.convolve(noise, np.ones(6) / 6, mode="same")
            add(noise * np.exp(-np.arange(ln) / SR * 22) * 0.16, start + pos * beat)
        for h in range(8):
            ln = int(0.05 * SR)
            hat = np.random.default_rng(seed + b * 100 + h).standard_normal(ln)
            hat = np.diff(hat, prepend=0)  # brighter
            swing = 0.06 * beat if h % 2 else 0
            add(hat * np.exp(-np.arange(ln) / SR * 80) * (0.05 if h % 2 else 0.075), start + h * beat / 2 + swing)

    # vinyl hiss + gentle wobble
    mix += np.random.default_rng(seed).standard_normal(n) * 0.004
    mix *= 1 + 0.02 * np.sin(2 * np.pi * 0.3 * t_all)
    # soft low-pass for warmth
    mix = np.convolve(mix, np.ones(3) / 3, mode="same")
    mix = mix[: int(seconds * SR)]
    mix *= _env(len(mix), 1.0, 1.5)
    rms = float(np.sqrt(np.mean(mix ** 2))) or 1.0
    mix = np.tanh(mix / rms * 0.16) * 0.9  # level by loudness; tanh softly limits the drum peaks
    data = (np.stack([mix, mix], axis=1) * 32767).astype(np.int16)
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())
    return out
