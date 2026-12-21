"""Synthesise the soundtrack of Akhri Roshni from path.json (written by scene.py).

    python3 sound.py path.json soundtrack.wav --tail 2

Layers: diesel putt-putt of the fishing boat, lapping water / breaking swell,
wind, rain, thunder after each lightning flash, and a soft low pad at the end.
Everything is generated; nothing is sampled.
"""
from __future__ import annotations

import argparse
import json
import wave

import numpy as np
from scipy.signal import butter, sosfilt

SR = 48000
# narration lines: (start, end) inside the narration file -> time in the film
VOICE_LINES = [((0.00, 5.25), 0.30), ((6.55, 11.60), 5.80), ((11.85, 15.75), 11.00), ((16.95, 20.85), 15.60),
               ((22.15, 27.55), 20.15), ((27.55, 31.30), 25.90), ((31.30, 34.10), 30.10)]


def bp(x, lo, hi):
    return sosfilt(butter(2, [lo, hi], btype="bandpass", fs=SR, output="sos"), x)


def lp(x, f):
    return sosfilt(butter(2, f, btype="lowpass", fs=SR, output="sos"), x)


def hp(x, f):
    return sosfilt(butter(2, f, btype="highpass", fs=SR, output="sos"), x)


def curve(values, fps, n):
    return np.interp(np.arange(n) / SR, np.arange(len(values)) / fps, values)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("out")
    ap.add_argument("--tail", type=float, default=2.0)
    ap.add_argument("--voice", help="narration wav (48 kHz) to place line by line")
    a = ap.parse_args()
    d = json.load(open(a.path))
    fps, fr = d["fps"], d["frames"]
    n = int((len(fr) / fps + a.tail) * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(11)
    storm = curve([f["storm"] for f in fr], fps, n)
    rain = curve([f["rain"] for f in fr], fps, n)
    engine = curve([f["engine"] for f in fr], fps, n)
    dist = curve([f["cam_dist"] for f in fr], fps, n)
    night = curve([1.0 if f["shot"] == "night" else 0.0 for f in fr], fps, n)
    end = len(fr) / fps
    gain_d = np.clip((14.0 / np.maximum(dist, 1)) ** 0.6, 0.25, 1.0)

    # diesel: 6.5 firings a second, each a damped low thump with some exhaust noise
    rate = 6.5 + 0.8 * storm
    phase = np.cumsum(rate / SR)
    pulse = np.exp(-((phase % 1.0) * 9.0)) * (np.floor(phase) % 2 * 0.25 + 0.75)
    thump = lp(rng.standard_normal(n), 220) * 2.0 + np.sin(2 * np.pi * 52 * t) * 0.6
    diesel = lp(pulse * thump, 900) * engine * gain_d * (1 - 0.35 * storm)

    # water: lapping in the calm, rolling surf as the storm builds
    noise = rng.standard_normal(n)
    swell = 0.55 + 0.45 * np.sin(2 * np.pi * t / (3.2 - 1.2 * storm))
    lap = bp(noise, 250, 1800) * (0.25 + 0.2 * np.sin(2 * np.pi * 0.9 * t) ** 2) * (1 - storm)
    surf = lp(noise, 700) * swell ** 2 * (0.15 + 1.1 * storm)
    water = lap * 0.5 + surf

    wind = bp(rng.standard_normal(n), 300, 2500) * (0.04 + 0.6 * storm ** 1.5) * (0.7 + 0.3 * np.sin(2 * np.pi * 0.13 * t))
    rainy = hp(rng.standard_normal(n), 2500) * 0.35 * rain + bp(rng.standard_normal(n), 900, 4000) * 0.12 * rain

    thunder = np.zeros(n)
    flashes = []
    vals = [f["flash"] for f in fr]
    for i in range(1, len(vals) - 1):
        if vals[i] > 0.6 and vals[i] >= vals[i - 1] and vals[i] >= vals[i + 1]:
            flashes.append(i / fps)
    for tf in flashes:
        s = int((tf + 0.35) * SR)
        m = min(n - s, int(4.5 * SR))
        if m <= 0:
            continue
        env = np.exp(-np.arange(m) / (1.2 * SR)) * (1 - np.exp(-np.arange(m) / (0.03 * SR)))
        crack = hp(rng.standard_normal(m), 1500) * np.exp(-np.arange(m) / (0.08 * SR)) * 0.8
        rumble = lp(rng.standard_normal(m), 120) * 3.5 * env
        thunder[s:s + m] += rumble + crack

    pad_env = np.clip((t - (end - 4.0)) / 1.5, 0, 1) * np.clip((end + a.tail - t) / 1.2, 0, 1)
    pad = sum(np.sin(2 * np.pi * f * t + k) for k, f in enumerate((110.0, 164.8, 220.0, 277.2))) * 0.05 * pad_env

    voice = np.zeros(n)
    if a.voice:
        with wave.open(a.voice) as w:
            ch = w.getnchannels()
            v = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64) / 32768.0
            if ch > 1:
                v = v.reshape(-1, ch).mean(1)
        for (s0, s1), at in VOICE_LINES:
            seg = v[int(s0 * SR):int(s1 * SR)]
            fade = np.minimum(1, np.minimum(np.arange(len(seg)), np.arange(len(seg))[::-1]) / (0.03 * SR))
            i = int(at * SR)
            m = min(len(seg), n - i)
            if m > 0:
                voice[i:i + m] += seg[:m] * fade[:m]
        voice /= (np.abs(voice).max() + 1e-9)
    active = lp(np.abs(voice), 3.0)
    duck = 1 - 0.55 * np.clip(active / (active.max() + 1e-9) * 3, 0, 1)
    mix = (diesel * 0.9 + water * 0.55 + wind * 0.5 + rainy + thunder * 0.9 + pad)
    mix *= np.clip((t) / 0.4, 0, 1) * np.clip((end + a.tail - t) / 1.0, 0, 1)
    mix = mix / (np.percentile(np.abs(mix), 99.7) + 1e-9) * 0.7
    mix = np.tanh(mix * 1.2) / np.tanh(1.2) * duck + voice * 0.85
    mix = np.tanh(mix * 1.05) / np.tanh(1.05)
    # light stereo: two decorrelated copies
    left = mix
    right = 0.85 * mix + 0.15 * np.roll(mix, int(0.011 * SR))
    pcm = (np.stack([left, right], 1) * 32000).astype(np.int16)
    with wave.open(a.out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print(f"wrote {a.out}: {n / SR:.1f}s, thunder at {[round(x, 2) for x in flashes]}")


if __name__ == "__main__":
    main()
