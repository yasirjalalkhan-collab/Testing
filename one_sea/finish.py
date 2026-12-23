"""One Sea, last stage: original soundtrack, Urdu narration, captions, final film.
    python3 finish.py CLIPS_DIR narration.wav font.ttf out.mp4 [--sound-only]"""
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

for p in (Path(__file__).resolve().parents[1] / "karachi_three_lights", Path("/home/claude/testing/karachi_three_lights")):
    if p.exists():
        sys.path.insert(0, str(p))
import sound as S  # noqa: E402
import voiceover as V  # noqa: E402

LEN = [6, 6, 6.5, 5, 6.5, 6.5, 6.5, 6, 8, 7, 6.5, 10]
CUT = np.concatenate([[0], np.cumsum(LEN)])
S.DUR = float(CUT[-1])
S.N = int(S.SR * S.DUR)
S.T = np.arange(S.N) / S.SR
SR, N, T = S.SR, S.N, S.T
c = lambda shot: float(CUT[shot - 1])
VOICE = [c(1) + 0.6, c(2) + 1.3, c(3) + 1.6, c(4) + 1.2, c(5) + 1.8, c(6) + 1.5, c(7) + 1.6, c(8) + 1.5, c(9) + 1.4, c(10) + 1.6, c(11) + 1.5, c(12) + 2.0, c(12) + 6.4]
TEXT = ["یہ مچھلی بڑی ہوتی،\nتو کئی گھروں کا چولہا جلتا۔", "سمندر ایک تھا،\nاور دوستی بھی۔", "جال بھر کر آتے تھے،\nاور گھر بھی۔", "پھر باریک جال آیا۔",
        "جو بڑی چھوٹی میں\nفرق نہیں کرتا۔", "ایک کنارے پر\nجال خالی رہ گئے۔", "دوسرے کنارے پر\nکشتیاں رک گئیں۔", "دوست، دوست کے\nسامنے آ گیا۔",
        "قصور نہ سندھ کا تھا، نہ بلوچستان کا۔\nقصور اس جال کا تھا۔", "قانونی جال،\nہر کشتی کا اندراج۔", "مشترکہ نگرانی، اور\nافزائش کے دنوں میں وقفہ۔",
        "سمندر بچے گا،\nتو دونوں کنارے بچیں گے۔", "آپ کے خیال میں\nحل کیا ہے؟"]


def steps(vals, fade=0.12):
    """One level per shot, with short ramps at the cuts."""
    k = []
    for i, v in enumerate(vals):
        k += [(CUT[i] + (fade if i else 0), v), (CUT[i + 1] - 0.001, v)]
    return S.env(*k)


def score():
    b = np.zeros((2, N))
    ch = [(38, 50, 57, 62, 65), (34, 46, 53, 58, 65), (41, 48, 53, 57, 60), (38, 45, 50, 53, 57), (38, 50, 53, 57), (31, 43, 50, 58, 62), (33, 45, 52, 57, 60),
          (34, 46, 53, 58, 62), (38, 50, 57, 62, 65), (31, 43, 50, 59, 62), (33, 45, 52, 57, 64), (38, 50, 57, 62, 66)]
    lev = [0.7, 0.75, 0.85, 0.9, 0.8, 0.7, 0.7, 0.85, 0.75, 0.9, 1.05, 1.15]
    for i, ms in enumerate(ch):
        for j, m in enumerate(ms):
            S.put(b, max(0, CUT[i] - 0.4), S.strings(m, LEN[i] + 1.6), 0.058 * lev[i], (j - 2) * 0.3)
    mot = [(0.2, 74), (2.4, 69), (4.8, 70), (c(2) + .1, 74), (c(2) + 4.0, 77), (c(2) + 4.7, 76), (c(3) + .2, 72), (c(3) + .8, 77), (c(3) + 4.5, 81), (c(3) + 5.3, 77),
           (c(6) + .3, 70), (c(6) + 4.4, 67), (c(7) + .4, 69), (c(7) + 4.4, 72), (c(8) + .2, 70), (c(8) + 4.2, 69), (c(9) + .3, 74), (c(9) + 6.2, 69), (c(9) + 6.9, 73),
           (c(10) + .1, 74), (c(10) + .8, 78), (c(10) + 4.6, 79), (c(10) + 5.6, 78), (c(11) + .1, 76), (c(11) + .8, 81), (c(11) + 5.0, 79), (c(12) + .1, 78), (c(12) + .9, 81), (c(12) + 5.2, 78), (c(12) + 8.6, 86)]
    for t, m in mot:
        S.put(b, t, S.pluck(m), 0.12, 0.25)
        S.put(b, t + 0.02, S.pluck(m - 12), 0.06, -0.25)
    for t, m, d in ((3.6, 69, 2.2), (c(2) + .4, 74, 1.4), (c(2) + 4.2, 77, 1.8), (c(3) + 4.4, 81, 1.8), (c(6) + .2, 70, 1.6), (c(6) + 4.4, 67, 2.0), (c(7) + 4.2, 65, 2.1), (c(8) + 4.0, 69, 1.9),
                    (c(9) + 6.0, 69, 1.8), (c(10) + .3, 78, 1.4), (c(10) + 4.6, 76, 2.2), (c(11) + 5.0, 81, 1.5), (c(12) + .2, 78, 1.8), (c(12) + 5.0, 74, 1.4), (c(12) + 8.4, 74, 1.5)):
        S.put(b, t, S.flute(m, d), 0.075, -0.15)

    def drum(f, d=0.7):
        t = np.arange(int(d * SR)) / SR
        return np.sin(2 * np.pi * (f * t + 14 * (1 - np.exp(-t * 18)) / 18)) * np.exp(-t * 7)
    for k, t in enumerate(np.arange(c(4) + 0.1, c(6) - 0.3, 0.9)):       # slow heartbeat under the trawl
        S.put(b, t, drum(58 if k % 2 == 0 else 72), 0.24 if k % 2 == 0 else 0.13)
    ir = np.arange(int(2.6 * SR)) / SR
    wet = np.stack([S.fftconvolve(b[i], S.filt(S.rng.standard_normal(len(ir)), "lowpass", 5000) * np.exp(-ir * 2.4))[:N] for i in (0, 1)])
    return b + wet / np.abs(wet).max() * np.abs(b).max() * 0.45


def effects():
    b = np.zeros((2, N))
    #             1    2    3    4    5    6    7    8    9    10   11   12
    lap = steps([.30, .55, .55, .60, .00, .35, .55, .50, .40, .40, .65, .45])
    wind = steps([.20, .25, .20, .30, .00, .60, .35, .65, .20, .25, .35, .15])
    for i in (0, 1):
        s = 0.5 + 0.5 * np.sin(2 * np.pi * T / 4.1 + i * 0.7)
        b[i] += S.filt(S.noise(), "lowpass", 600) * lap * (0.35 + 0.65 * s ** 2) * 0.75
        b[i] += S.filt(S.noise(), "bandpass", [400, 2800]) * lap * (0.2 + 0.8 * s ** 3) * 0.16
        g = 0.6 + 0.4 * np.sin(2 * np.pi * 0.16 * T + i) * np.sin(2 * np.pi * 0.073 * T + 1)
        b[i] += S.filt(S.noise(), "bandpass", [200, 900]) * wind * g * 0.42
        b[i] += S.filt(S.noise(), "lowpass", 160) * steps([0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0]) * 1.4      # under water
    under = steps([0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0])
    eng = steps([0, .30, .06, .95, 0, 0, 0, 0, 0, 0, .50, 0])
    ph = np.cumsum(np.where((T > c(4)) & (T < c(5)), 5.4, 7.2)) / SR
    th = np.exp(-(ph % 1) * 8) * (0.75 + 0.25 * (np.floor(ph) % 2))
    raw = th * (S.filt(S.noise(), "lowpass", 240) * 2 + 0.6 * np.sin(2 * np.pi * 50 * T))
    b += S.filt(raw, "lowpass", 900) * eng * 0.42 + S.filt(raw, "lowpass", 150) * under * 0.40
    r = np.random.default_rng(11)
    for t0 in r.uniform(c(5) + .2, c(6) - .6, 26):                                                       # bubbles
        t = np.arange(int(0.10 * SR)) / SR
        f = r.uniform(320, 760) * (1 + 3.5 * t)
        S.put(b, t0, np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / 0.10) ** 2, 0.07, r.uniform(-.6, .6))
    for t0, f0, g, p in ((3.9, 1500, .6, -.5), (c(2) + .5, 1600, .9, .4), (c(2) + 3.9, 1450, .8, -.3), (c(3) + .4, 1700, .6, .5), (c(7) + 4.6, 1500, .6, .3), (c(10) + .3, 1650, .8, -.4),
                         (c(10) + 5.2, 1500, .8, .4), (c(12) + .5, 1550, .7, .4), (c(12) + 8.6, 1650, .8, -.3)):
        for k in range(3):
            t = np.arange(int(0.26 * SR)) / SR
            q = 2 * np.pi * np.cumsum(f0 * (1 + 0.35 * np.sin(np.pi * t / 0.26)) * (1 - 0.06 * k)) / SR
            S.put(b, t0 + k * 0.31, (np.sin(q) + .5 * np.sin(2 * q) + .25 * np.sin(3 * q)) * np.sin(np.pi * t / 0.26) ** 1.5, 0.028 * g, p)

    def slap(d=0.09):                                                  # wet fish on planks
        t = np.arange(int(d * SR)) / SR
        return np.sin(2 * np.pi * 150 * t) * np.exp(-t * 60) + S.filt(S.rng.standard_normal(len(t)), "bandpass", [500, 3500]) * np.exp(-t * 70) * 0.8
    for t0 in (0.52, 1.30, 1.62, 1.74, 1.86, 2.17, 2.29, 2.98):
        S.put(b, t0, slap(), 0.22, r.uniform(-.3, .3))
    for t0 in np.concatenate([r.uniform(c(3), c(4) - .1, 34), r.uniform(c(12) + .2, c(12) + 2, 5)]):      # drips
        t = np.arange(int(0.05 * SR)) / SR
        S.put(b, t0, np.sin(2 * np.pi * r.uniform(900, 1900) * t * (1 + 4 * t)) * np.exp(-t * 90), 0.05, r.uniform(-.5, .5))
    for t0 in (c(7) + .7, c(7) + 3.9, c(8) + .6, c(8) + 3.9, c(6) + 4.6, c(10) + 4.9):                    # hull and rope creaks
        t = np.arange(int(0.8 * SR)) / SR
        f = 210 + 60 * np.sin(2 * np.pi * 1.1 * t)
        grain = (np.sin(2 * np.pi * np.cumsum(f * 0.16) / SR) > 0.55).astype(float)
        S.put(b, t0, S.filt(grain * S.rng.standard_normal(len(t)), "bandpass", [300, 1500]) * np.sin(np.pi * t / 0.8) ** 2, 0.16, r.uniform(-.4, .4))
    for t0, g in ((c(12) + .1, .14), (c(12) + 3.05, .24)):                                                # the fish slip away
        t = np.arange(int(0.6 * SR)) / SR
        S.put(b, t0, S.filt(S.rng.standard_normal(len(t)), "bandpass", [500, 5000]) * np.exp(-t * 9) * np.minimum(1, t / .02), g)
    return b


def soundtrack(nar, out):
    x = S.filt(V.read_mono(nar), "highpass", 75)
    voice, active, spans = np.zeros(N), np.zeros(N), []
    lines = V.split_lines(x, 13)
    for k, ((a, z), t0) in enumerate(zip(lines, VOICE)):
        s = V.compress(x[a:z])
        s = s / np.sqrt((s[np.abs(s) > 0.01] ** 2).mean()) * 0.135
        f = int(0.03 * SR)
        s[:f] *= np.linspace(0, 1, f)
        s[-f:] *= np.linspace(1, 0, f)
        i = int(t0 * SR)
        voice[i:i + len(s)] += s
        active[max(0, i - int(0.15 * SR)):i + len(s)] = 1
        spans.append((t0, t0 + len(s) / SR))
        end = CUT[min(k, 11) + 1]
        print(f"line {k + 1:2d} {t0:5.2f}-{spans[-1][1]:5.2f} shot ends {end:4.1f} {'ok' if spans[-1][1] < end else 'OVERRUN'}")
    m, fx = score(), effects()
    m = m / np.abs(m).max() * 0.44
    fx = np.tanh(fx * 1.5) * 0.80
    bed = (m * steps([.8, 1, 1, .9, .6, .9, .9, 1, .8, 1, 1, 1], 0.5) + fx) * S.env((0, 0), (0.25, 1), (S.DUR - 1.2, 1), (S.DUR, 0))
    bed = np.tanh(bed / np.percentile(np.abs(bed), 99.9) * 0.9) * 0.72
    k = int(0.35 * SR)
    bed *= 1 - 0.68 * np.convolve(active, np.hanning(k) / np.hanning(k).sum(), "same")
    mix = np.tanh((bed + voice * 1.3) * 1.05) * 0.88
    v = np.abs(voice) > 0.01
    print("voice over bed %.1f dB, peak %.2f" % (20 * np.log10(np.sqrt((voice[v] ** 2).mean()) * 1.3 / np.sqrt((bed[:, v] ** 2).mean())), np.abs(mix).max()))
    with wave.open(out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((mix.T * 32000).astype(np.int16).tobytes())
    return spans


def captions(font_path, out_dir, w=720, h=1280, centre=0.75):
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    for i, text in enumerate(TEXT, 1):
        rows, size = text.split("\n"), 50
        while True:
            font = ImageFont.truetype(font_path, size, layout_engine=ImageFont.Layout.RAQM)
            kw = dict(font=font, direction="rtl", language="ur")
            d0 = ImageDraw.Draw(Image.new("L", (8, 8)))
            bx = [d0.textbbox((0, 0), r, **kw) for r in rows]
            if max(b[2] - b[0] for b in bx) <= w * 0.86:
                break
            size -= 2
        step = int(size * 1.95)
        y0 = h * centre - (bx[0][1] + bx[-1][3] + step * (len(rows) - 1)) / 2
        pos = [((w - (b[2] - b[0])) / 2 - b[0], y0 + step * j) for j, b in enumerate(bx)]
        glow = Image.new("L", (w, h), 0)
        for r, p in zip(rows, pos):
            ImageDraw.Draw(glow).text(p, r, fill=255, stroke_width=5, **kw)
        soft = glow.filter(ImageFilter.GaussianBlur(20)).point(lambda v: min(175, int(v * 1.7)))
        edge = glow.filter(ImageFilter.GaussianBlur(3)).point(lambda v: min(225, int(v * 1.3)))
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        im.putalpha(Image.fromarray(np.maximum(np.asarray(soft), np.asarray(edge))))
        for r, p in zip(rows, pos):
            ImageDraw.Draw(im).text(p, r, fill=(255, 248, 232, 255), **kw)
        im.save(f"{out_dir}/cap_{i:02d}.png")
        print("caption", i, "size", size, "rows", len(rows), "y %.2f-%.2f" % (im.getbbox()[1] / h, im.getbbox()[3] / h))


def main(clips, nar, font, out, only=False):
    work = Path(out).resolve().parent / "finish_work"
    work.mkdir(exist_ok=True)
    spans = soundtrack(nar, str(work / "mix.wav"))
    captions(font, str(work))
    if only:
        return
    cmd, fl, last = ["ffmpeg", "-loglevel", "error", "-y"], [], "v0"
    for i in range(12):
        cmd += ["-i", f"{clips}/shot_{i + 1:02d}.mp4"]
    for i in range(13):
        cmd += ["-loop", "1", "-framerate", "24", "-t", str(S.DUR), "-i", str(work / f"cap_{i + 1:02d}.png")]
    cmd += ["-i", str(work / "mix.wav")]
    fl.append("".join(f"[{i}:v]" for i in range(12)) + f"concat=n=12:v=1:a=0,fade=t=out:st={S.DUR - 0.9}:d=0.9[v0]")
    for i, (a, z) in enumerate(spans):
        a, z = a - 0.15, min(z + 0.55, CUT[min(i, 11) + 1] - 0.10) if i != 11 else z + 0.5
        if i == 12:
            z = S.DUR - 0.3
        fl.append(f"[{12 + i}:v]format=rgba,fade=t=in:st={a:.2f}:d=0.25:alpha=1,fade=t=out:st={z - 0.25:.2f}:d=0.25:alpha=1[c{i}]")
        fl.append(f"[{last}][c{i}]overlay=enable='between(t,{a:.2f},{z:.2f})':shortest=0[v{i + 1}]")
        last = f"v{i + 1}"
    cmd += ["-filter_complex", ";".join(fl), "-map", f"[{last}]", "-map", "25:a", "-t", str(S.DUR), "-r", "24", "-c:v", "libx264", "-crf", "17", "-preset", "slow", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out]
    subprocess.run(cmd, check=True)


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    main(*a, only="--sound-only" in sys.argv)
