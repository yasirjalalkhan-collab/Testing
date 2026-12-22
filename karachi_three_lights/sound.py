"""Original soundtrack for Three Lights, fully synthesised: score, sea, wind, rain, thunder, diesel, gulls, small foley.
    python3 sound.py soundtrack.wav"""
import sys
import wave

import numpy as np
from scipy.signal import butter, fftconvolve, sosfilt

SR, DUR = 48000, 60.0
N = int(SR * DUR)
T = np.arange(N) / SR
rng = np.random.default_rng(7)


def filt(x, kind, f):
    return sosfilt(butter(2, f, btype=kind, fs=SR, output="sos"), x)


def env(*keys):
    ts, vs = zip(*keys)
    return np.interp(T, ts, vs)


def noise():
    return rng.standard_normal(N)


def put(buf, at, sig, gain=1.0, pan=0.0):
    i = int(at * SR)
    m = min(len(sig), N - i)
    if m > 0:
        buf[0, i:i + m] += sig[:m] * gain * np.cos((pan + 1) * np.pi / 4)
        buf[1, i:i + m] += sig[:m] * gain * np.sin((pan + 1) * np.pi / 4)


def note(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def pluck(m, dur=3.0):
    """Soft struck string (santoor-like)."""
    t, f = np.arange(int(dur * SR)) / SR, note(m)
    s = sum(np.sin(2 * np.pi * f * h * (1 + 0.0004 * h * h) * t) * np.exp(-t * (1.3 + 0.9 * h)) / h ** 1.2 for h in range(1, 8))
    return s * np.minimum(1, t / 0.004) * np.minimum(1, (dur - t) / 0.2)


def strings(m, dur, att=1.2):
    t, f, out = np.arange(int(dur * SR)) / SR, note(m), 0
    for det, ph in ((-0.11, 0.0), (0.0, 1.7), (0.12, 3.1)):
        vib = 0.0035 * np.sin(2 * np.pi * (4.7 + det) * t + ph)
        p = 2 * np.pi * np.cumsum(f * 2 ** (det / 12) * (1 + vib)) / SR + ph
        out = out + sum(np.sin(h * p) / h ** 1.7 for h in range(1, 9))
    return out / 3 * np.minimum(1, t / att) * np.minimum(1, (dur - t) / 1.4)


def flute(m, dur):
    t, f = np.arange(int(dur * SR)) / SR, note(m)
    p = 2 * np.pi * np.cumsum(f * (1 + 0.006 * np.sin(2 * np.pi * 5.1 * t) * np.clip(t / 0.5 - 0.4, 0, 1))) / SR
    breath = filt(rng.standard_normal(len(t)), "bandpass", [f * 0.9, min(f * 3, 9000)]) * 0.10
    return (np.sin(p) + 0.28 * np.sin(2 * p) + 0.08 * np.sin(3 * p) + breath) * np.minimum(1, t / 0.12) * np.minimum(1, (dur - t) / 0.25)


def score():
    b = np.zeros((2, N))
    # harmony: D minor through the storm, opening into D major at the lanterns and the sunrise
    chords = [(0, 5, (38, 50, 57, 62, 65)), (5, 5, (34, 46, 53, 58, 65)), (10, 5, (31, 43, 50, 58, 62)), (15, 5, (33, 45, 52, 57, 61)),
              (20, 5, (38, 45, 50, 53, 57)), (25, 5, (34, 46, 53, 62, 65)), (30, 5, (38, 50, 57, 62, 66)), (35, 5, (31, 43, 50, 59, 62)),
              (40, 5, (28, 40, 47, 55, 59)), (45, 5, (33, 45, 52, 57, 64)), (50, 5, (31, 43, 50, 59, 66)), (55, 5, (38, 50, 57, 62, 66))]
    lev = {10: 0.8, 15: 0.9, 40: 1.05, 45: 1.15, 50: 1.2, 55: 1.25}
    for s, d, ms in chords:
        for i, m in enumerate(ms):
            put(b, max(0, s - 0.4), strings(m, d + 1.6), 0.060 * lev.get(s, 0.7), (i - 2) * 0.3)
    # the three-note "light" motif, one note for every lantern, then complete
    motif = [(0.8, 74), (1.9, 77), (3.0, 76), (5.8, 74), (7.0, 70), (8.2, 69), (26.6, 69), (27.8, 74), (30.9, 74), (32.5, 78), (34.1, 81),
             (36.2, 74), (37.0, 78), (37.8, 81), (38.8, 79), (46.0, 69), (46.5, 74), (47.0, 76), (47.5, 81), (48.6, 78),
             (55.6, 74), (56.4, 78), (57.2, 81), (58.4, 86)]
    for t, m in motif:
        put(b, t, pluck(m), 0.13, 0.25)
        put(b, t + 0.02, pluck(m - 12), 0.06, -0.25)
    for t, m, d in ((2.0, 69, 2.4), (6.5, 65, 2.8), (35.4, 74, 2.2), (37.6, 73, 1.0), (38.6, 71, 1.6), (50.4, 74, 1.4), (51.8, 78, 1.4),
                    (53.2, 76, 1.8), (55.2, 81, 1.8), (57.0, 79, 0.9), (57.9, 78, 2.0)):
        put(b, t, flute(m, d), 0.085, -0.15)
    # frame-drum pulse under the danger scenes
    def drum(f=70, d=0.6):
        t = np.arange(int(d * SR)) / SR
        return np.sin(2 * np.pi * (f * t + 14 * (1 - np.exp(-t * 18)) / 18)) * np.exp(-t * 8) + filt(rng.standard_normal(len(t)), "lowpass", 900) * np.exp(-t * 45) * 0.5
    for s, e, step in ((10.0, 16.4, 0.8), (40.0, 45.0, 0.625)):
        for k, t in enumerate(np.arange(s, e, step)):
            put(b, t, drum(66 if k % 4 == 0 else 88), (0.30 if k % 4 == 0 else 0.16), 0)
    ir_t = np.arange(int(2.4 * SR)) / SR
    wet = np.stack([fftconvolve(b[c], filt(rng.standard_normal(len(ir_t)), "lowpass", 5000) * np.exp(-ir_t * 2.6))[:N] for c in (0, 1)])
    return b + wet / (np.abs(wet).max() + 1e-9) * np.abs(b).max() * 0.45


def effects():
    b = np.zeros((2, N))
    storm = env((0, 0), (9.9, 0.05), (10.05, 0.7), (15, 0.85), (24.9, 0.9), (25.05, 0.45), (34.9, 0.45), (35.05, 0.75), (45, 0.8), (45.1, 0.45), (50, 0.3), (55, 0.05), (60, 0.0))
    rain = env((0, 0), (9.9, 0), (10.1, 0.5), (15, 1), (45, 0.9), (50, 0.45), (54, 0.1), (56, 0))
    for c in (0, 1):
        n1, slow = noise(), 0.5 + 0.5 * np.sin(2 * np.pi * T / 4.3 + c * 0.7)
        b[c] += filt(n1, "lowpass", 650) * (0.10 + 0.60 * storm) * (0.45 + 0.55 * slow ** 2)
        b[c] += filt(noise(), "bandpass", [350, 2600]) * (0.030 + 0.05 * storm) * (0.3 + 0.7 * slow ** 3)
        gust = 0.6 + 0.4 * np.sin(2 * np.pi * 0.17 * T + c) * np.sin(2 * np.pi * 0.071 * T + 1)
        b[c] += filt(noise(), "bandpass", [220, 1100]) * (0.02 + 0.34 * storm ** 1.4) * gust
        b[c] += (filt(noise(), "highpass", 3000) * 0.040 + filt(noise(), "bandpass", [900, 4000]) * 0.035) * rain
    for tf, g in ((16.6, 1.0), (22.2, 0.30), (38.0, 0.35), (41.7, 0.28)):
        t = np.arange(int(5 * SR)) / SR
        x = filt(rng.standard_normal(len(t)), "lowpass", 130) * 3.2 * np.exp(-t / 1.4) * (1 - np.exp(-t / 0.03)) * (1 + 0.5 * np.sin(2 * np.pi * 2.3 * t))
        if g > 0.9:
            x += filt(rng.standard_normal(len(t)), "highpass", 1200) * np.exp(-t / 0.10) * 0.9
        put(b, tf + (0.10 if g > 0.9 else 0.9), x, 0.55 * g)
    # diesel engine whenever the boat is near the camera; idles down at the jetty
    eng = env((0, 0), (9.95, 0), (10.05, 0.8), (14.95, 0.8), (15.05, 0.05), (19.95, 0.05), (20.05, 0.5), (24.95, 0.5), (25.05, 0), (34.95, 0),
              (35.05, 0.4), (39.95, 0.4), (40.05, 0.85), (44.95, 0.85), (45.05, 0.1), (49.95, 0.1), (50.05, 0.45), (54, 0.7), (55, 0.3), (57, 0))
    ph = np.cumsum(env((0, 7.5), (50, 7.5), (54, 5), (57, 3.5), (60, 3.5))) / SR
    thump = np.exp(-(ph % 1) * 8) * (0.75 + 0.25 * (np.floor(ph) % 2))
    d = filt(thump * (filt(noise(), "lowpass", 240) * 2 + 0.6 * np.sin(2 * np.pi * 52 * T)), "lowpass", 900) * eng * 0.42
    b += d
    # gulls at dusk and at dawn
    for t0, f0, g, p in ((0.9, 1500, 1, -0.5), (2.7, 1750, 0.7, 0.4), (4.1, 1400, 0.8, 0.1), (7.4, 1600, 0.6, -0.3), (55.8, 1650, 0.8, 0.5), (57.6, 1450, 0.9, -0.4), (58.9, 1700, 0.6, 0.2)):
        for k in range(3):
            t = np.arange(int(0.26 * SR)) / SR
            f = f0 * (1 + 0.35 * np.sin(np.pi * t / 0.26)) * (1 - 0.06 * k)
            p_ = 2 * np.pi * np.cumsum(f) / SR
            put(b, t0 + k * 0.31, (np.sin(p_) + 0.5 * np.sin(2 * p_) + 0.25 * np.sin(3 * p_)) * np.sin(np.pi * t / 0.26) ** 1.5, 0.030 * g, p)
    # red signal: a small horn answering each flash; soft ignition breaths; footsteps on wood
    for t0 in (20.6, 21.7, 22.8):
        t = np.arange(int(0.45 * SR)) / SR
        put(b, t0, sum(np.sin(2 * np.pi * 311 * h * t) / h for h in (1, 2, 3)) * np.minimum(1, np.minimum(t / 0.03, (0.45 - t) / 0.08)), 0.05)
    for t0 in (26.0, 30.9, 32.5, 34.1):
        t = np.arange(int(0.7 * SR)) / SR
        put(b, t0, filt(rng.standard_normal(len(t)), "bandpass", [400, 3500]) * np.exp(-t * 6) * np.minimum(1, t / 0.05), 0.14, 0.2)
    for t0 in (30.2, 30.55, 31.4, 31.75, 32.1, 32.45, 33.0, 33.35, 33.7, 34.05, 55.3, 55.8, 56.3):
        t = np.arange(int(0.16 * SR)) / SR
        put(b, t0, np.sin(2 * np.pi * 120 * t) * np.exp(-t * 35) + filt(rng.standard_normal(len(t)), "lowpass", 1500) * np.exp(-t * 60) * 0.4, 0.13)
    return b


def main(out):
    m, fx = score(), effects()
    m = m / np.abs(m).max() * 0.50
    fx = np.tanh(fx * 1.6) * 0.75
    x = m * env((0, 1), (14, 1), (16.5, 0.6), (19, 0.7), (25, 1), (60, 1)) + fx
    x *= env((0, 0), (0.6, 1), (58.4, 1), (60, 0))
    x = np.tanh(x / np.percentile(np.abs(x), 99.9) * 0.95) * 0.88
    with wave.open(out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x.T * 32000).astype(np.int16).tobytes())
    print("wrote", out, "music rms", round(float(m.std()), 3), "fx rms", round(float(fx.std()), 3))


if __name__ == "__main__":
    main(sys.argv[1])
