"""Synthesise the jet soundtrack from the flight data that scene.py writes (path.json).

    python3 sound.py path.json soundtrack.wav --tail 3

Nothing is sampled from recordings: every sound is generated here.
Layers: low engine roar, turbine whine with Doppler shift, fan buzz on close shots,
wind, gear clunk, tyre chirp on touchdown and the roar of reverse thrust.
"""
from __future__ import annotations

import argparse
import json
import wave

import numpy as np
from scipy.signal import butter, sosfilt

SR = 48000
C = 343.0


def band(noise, lo, hi):
    sos = butter(2, [lo, hi], btype="bandpass", fs=SR, output="sos")
    return sosfilt(sos, noise)


def lowpass(x, f):
    return sosfilt(butter(2, f, btype="lowpass", fs=SR, output="sos"), x)


def highpass(x, f):
    return sosfilt(butter(2, f, btype="highpass", fs=SR, output="sos"), x)


def per_sample(values, n_frames, fps, n):
    t_frames = np.arange(n_frames) / fps
    t = np.arange(n) / SR
    return np.interp(t, t_frames, values)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("out")
    ap.add_argument("--tail", type=float, default=3.0, help="seconds of fade after the last frame")
    a = ap.parse_args()
    data = json.load(open(a.path))
    fps = data["fps"]
    fr = data["frames"]
    nf = len(fr)
    n = int((nf / fps + a.tail) * SR)
    rng = np.random.default_rng(7)

    jet = np.array([f["jet"] for f in fr])
    cam = np.array([f["cam"] for f in fr])
    right = np.array([f["right"] for f in fr])
    rel = jet - cam
    dist = np.maximum(np.linalg.norm(rel, axis=1), 1.0)
    # radial speed from frame differences inside each shot (cuts give no Doppler jump)
    shots = [f["shot"] for f in fr]
    vr = np.zeros(nf)
    for i in range(1, nf):
        if shots[i] == shots[i - 1]:
            vr[i] = -(dist[i] - dist[i - 1]) * fps          # + when approaching
    vr[0] = vr[1] if nf > 1 else 0
    for i in range(1, nf):
        if shots[i] != shots[i - 1]:
            vr[i] = vr[i + 1] if i + 1 < nf and shots[i + 1] == shots[i] else 0
    pan = np.clip(np.einsum("ij,ij->i", rel, right) / dist, -1, 1)
    throttle = np.array([f["throttle"] for f in fr])
    reverse = np.array([f["reverse"] for f in fr])
    onground = np.array([1.0 if f["onground"] else 0.0 for f in fr])
    attached = np.array([1.0 if f["attached"] else 0.0 for f in fr])

    # loudness falls with distance; far sound loses its highs
    gain = np.clip((25.0 / dist) ** 0.55, 0.2, 1.0)
    near = np.clip(1.0 - (dist - 15) / 400.0, 0, 1)
    doppler = C / np.maximum(C - np.clip(vr, -250, 250), 60.0)

    # smooth the per-frame curves a little so cuts do not click
    def ps(x):
        y = per_sample(x, nf, fps, n)
        k = int(0.03 * SR)
        return np.convolve(y, np.ones(k) / k, mode="same")

    G, NEAR, DOP, THR, REV, PAN, ATT = map(ps, (gain, near, doppler, throttle, reverse, pan, attached))
    end = int(nf / fps * SR)
    fade = np.ones(n)
    fade[end:] = np.linspace(1, 0, n - end) ** 2

    white = rng.standard_normal(n)
    brown = np.cumsum(rng.standard_normal(n))
    brown = highpass(brown, 20)
    brown /= np.max(np.abs(brown)) + 1e-9

    roar = band(white, 50, 700) * 0.9 + brown * 0.6
    roar_far = lowpass(roar, 260)
    roar = roar_far + (roar - roar_far) * NEAR
    roar *= (0.35 + 0.9 * THR + 1.6 * REV)

    # turbine whine: two partials, Doppler-shifted, with a slow wobble
    t = np.arange(n) / SR
    wob = 1 + 0.004 * np.sin(2 * np.pi * 0.7 * t)
    f0 = (1400 + 1100 * THR) * wob * DOP
    phase = 2 * np.pi * np.cumsum(f0) / SR
    whine = np.sin(phase) * 0.5 + np.sin(1.53 * phase) * 0.25 + np.sin(2.07 * phase) * 0.12
    whine *= (0.15 + 0.6 * NEAR) * (0.5 + THR)

    # fan buzz-saw, only loud when the camera is right at the engine
    buzz_f = (95 + 60 * THR) * DOP
    bph = 2 * np.pi * np.cumsum(buzz_f) / SR
    buzz = (2 * ((bph / (2 * np.pi)) % 1.0) - 1) * 0.35
    buzz = lowpass(buzz, 1800)
    buzz_gain = ps(np.clip(1 - (dist - 2) / 12.0, 0, 1))
    buzz *= buzz_gain * 0.6

    wind = highpass(white, 400) * 0.25 * (0.3 + 0.7 * ATT)
    wind = lowpass(wind, 5000)

    mono = (roar * 0.55 + whine * 0.35 + buzz) * G + wind * 0.6 * G

    # one-off events
    def burst(at_frame, dur, f_lo, f_hi, level, chirp=False):
        s0 = int(at_frame / fps * SR)
        m = int(dur * SR)
        if s0 >= n:
            return
        m = min(m, n - s0)
        env = np.exp(-np.linspace(0, 6, m))
        if chirp:
            f = np.linspace(f_hi, f_lo, m)
            sig = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.6 + band(rng.standard_normal(m), 900, 4000) * 0.6
        else:
            sig = band(rng.standard_normal(m), f_lo, f_hi)
        mono[s0:s0 + m] += sig * env * level * gain[min(at_frame, nf - 1)] * 3

    gear = [f["gear"] for f in fr]
    for i in range(1, nf):
        if gear[i - 1] < 0.02 <= gear[i]:
            burst(i, 0.25, 60, 400, 0.8)
        if gear[i - 1] < 0.98 <= gear[i]:
            burst(i, 0.35, 40, 250, 1.2)
        if onground[i] and not onground[i - 1] and shots[i] == shots[i - 1]:
            burst(i, 0.35, 700, 2600, 1.6, chirp=True)
            burst(i + 4, 0.3, 700, 2400, 1.1, chirp=True)
            burst(i, 0.4, 30, 160, 2.0)

    mono *= fade
    left = mono * np.sqrt(0.5 * (1 - PAN))
    rightc = mono * np.sqrt(0.5 * (1 + PAN))
    st = np.stack([left, rightc], axis=1)
    st /= np.percentile(np.abs(st), 99.7) + 1e-9   # loud but even; the limiter below takes the peaks
    st = np.tanh(st * 1.6) / np.tanh(1.6) * 0.89
    pcm = (st * 32767).astype(np.int16)
    with wave.open(a.out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print(f"Soundtrack {n / SR:.1f}s written to {a.out}")


if __name__ == "__main__":
    main()
