#!/usr/bin/env python3
"""Hit-synced edit: a clip change on EVERY detected hit (kicks at irregular spacing), with the transition style
changing per section: "jump" (small cuts inside one shot), "aura" (B&W ink pops around the new car), "flash".
cfg: out, song, size, fps, cuts [sec...], end, logo, logo_in/out, sections [[t0, t1, style, [[src,start],...]]]
usage: python3 hit_edit.py cfg.json
"""
import json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np, cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from medusa import Anim

cfg = json.load(open(sys.argv[1]))
W, H = cfg.get("size", [1920, 960]); FPS = cfg.get("fps", 30)
GRADE = cfg.get("grade", "hue=s=0,curves=preset=medium_contrast")
CACHE = os.path.dirname(os.path.abspath(cfg["out"])) + "/cache"; os.makedirs(CACHE, exist_ok=True)
cuts = sorted(cfg["cuts"]); END = cfg["end"]
bounds = [0.0] + [c for c in cuts if 0.05 < c < END - .05] + [END]


def src_fps(src):
    n, d = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=r_frame_rate",
                           "-of", "csv=p=0", src], capture_output=True, text=True).stdout.strip().split("/")
    return float(n) / float(d)


def grab(src, start, dur):
    r = src_fps(src)
    tf = f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1:scd=none" if r < FPS - 1.5 else f"fps={FPS}"
    vf = f"{tf},scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},{GRADE}"
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-i", src, "-t", f"{dur + .25:.3f}", "-an",
                        "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    a = np.frombuffer(p.stdout, np.uint8).reshape(-1, H, W, 3)
    n = int(np.ceil(dur * FPS)) + 3
    if len(a) < n:
        a = np.concatenate([a, np.repeat(a[-1:], n - len(a), 0)])
    return a[:n]


# ---- assign a source window to every segment
segs = []  # (t0, t1, style, src, start)
for t0s, t1s, style, pool in cfg["sections"]:
    seg_b = sorted(set([t0s] + [b for b in bounds if t0s + .02 < b < t1s - .02] + [t1s]))
    if style == "jump":  # small cuts: each pool shot spans several hits, jumping ahead at every hit
        per = max(1, int(np.ceil((len(seg_b) - 1) / len(pool))))
        for i in range(len(seg_b) - 1):
            src, st = pool[min(i // per, len(pool) - 1)]
            j = i % per
            segs.append((seg_b[i], seg_b[i + 1], style, src, st + (seg_b[i] - seg_b[i - j]) + cfg.get("jump_skip", .35) * j))
    else:
        for i in range(len(seg_b) - 1):
            src, st = pool[i % len(pool)]
            segs.append((seg_b[i], seg_b[i + 1], style, src, st))
segs.sort()
# ---- keep every window inside ONE source scene (shift past / before scene cuts)
_sc = {}
def scene_cuts(src):
    if src not in _sc:
        fn = f"{CACHE}/scenes_{os.path.basename(src)}.npy"
        if not os.path.exists(fn):
            raw = subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-vf", "scale=96:48", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                                 capture_output=True).stdout
            f = np.frombuffer(raw, np.uint8).reshape(-1, 48, 96).astype(np.float32); r = src_fps(src)
            d = np.abs(np.diff(f, axis=0)).mean((1, 2))
            np.save(fn, np.array([(i + 1) / r for i in range(len(d)) if d[i] > 14 and d[i] > 3 * np.median(d[max(0, i - 6):i + 7])]))
        _sc[src] = np.load(fn)
    return _sc[src]
fixed = []
for t0, t1, style, src, st in segs:
    dur = t1 - t0 + .1
    for _ in range(3):
        c = [x for x in scene_cuts(src) if st < x < st + dur]
        if not c: break
        nxt = [x for x in scene_cuts(src) if x > c[0] + .01]
        st = c[0] + .05 if (not nxt or nxt[0] - c[0] > dur + .1) else c[0] - dur - .05
    fixed.append((t0, t1, style, src, st))
segs = fixed
print(len(segs), "segments")

# ---- cutouts for aura pops (separate processes; bria needs ~9GB)
aura_idx = [k for k, s in enumerate(segs) if s[2] == "aura" and s[1] - s[0] >= cfg.get("aura_min", .2)]
keys = {k: f"{os.path.basename(segs[k][3])}_{segs[k][4]:.2f}_{W}" for k in aura_idx}
need = [k for k in aura_idx if not os.path.exists(f"{CACHE}/car_{keys[k]}.png")]
if need:
    from car_cut import car_alpha_batch
    imgs = [grab(segs[k][3], segs[k][4], 1 / FPS)[0] for k in need]
    for k, al in zip(need, car_alpha_batch(imgs)):
        cv2.imwrite(f"{CACHE}/car_{keys[k]}.png", (al * 255).astype(np.uint8))
alpha = {k: cv2.resize(cv2.imread(f"{CACHE}/car_{keys[k]}.png", 0), (W, H)).astype(np.float32) / 255 for k in aura_idx}

with ThreadPoolExecutor(cfg.get("threads", 6)) as ex:
    frames = list(ex.map(lambda s: grab(s[3], s[4], s[1] - s[0]), segs))

# ---- B&W ink (approved look) for aura pops
sw, sh = W // 2, H // 2; ks = min(W, H) / 1080 / 2
gx, gy = np.meshgrid(np.arange(sw, dtype=np.float32), np.arange(sh, dtype=np.float32))
N = dict(wx=Anim(sh, sw, 70 * ks, 11), wy=Anim(sh, sw, 70 * ks, 12), body=Anim(sh, sw, 45 * ks, 13),
         ridge=Anim(sh, sw, 60 * ks, 14, oct_=2), fine=Anim(sh, sw, 16 * ks, 15, oct_=4), micro=Anim(sh, sw, 5 * ks, 16, oct_=2))


def ink(dist, tt, reach, grow):
    amp = 14 * ks * max(reach, 1) * 1.25
    d = cv2.remap(dist, gx + (N["wx"].at(tt) - .5) * 2 * amp, gy + (N["wy"].at(tt) - .5) * 2 * amp, cv2.INTER_LINEAR, borderValue=1e4)
    b = N["body"].at(tt * .8); fn = N["fine"].at(tt * 1.5)
    Rm = 42 * ks * reach * np.clip((b - .38) * 3.4, 0, 2.6) * grow + 1e-3
    vm = 1 - d / Rm + (fn - .5) * .55 + (N["micro"].at(tt * 2) - .5) * .3
    shade = .62 + .38 * np.clip((N["ridge"].at(tt) - .25) * 2, 0, 1)
    g = np.full(d.shape, -1, np.float32); cl = vm > 0; g[cl] = shade[cl]
    g[cl & (vm < .55) & (fn < .25)] = .06
    bk = (vm > .5) & (N["body"].at(tt * 1.7 + 3) > .45); g[bk] = .04; g[bk & (fn > .8)] = .85
    a = (g >= 0).astype(np.float32)
    c = cv2.GaussianBlur(np.clip(g, 0, 1), (0, 0), .7); a = cv2.GaussianBlur(a, (0, 0), .7); c = c / np.maximum(a, 1e-3)
    return cv2.resize(c, (W, H)), cv2.resize(a, (W, H))


dists = {k: cv2.distanceTransform((cv2.resize(alpha[k], (sw, sh)) < .5).astype(np.uint8), cv2.DIST_L2, 5) for k in aura_idx}

logo = cv2.cvtColor(cv2.imread(cfg["logo"]), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
la = np.clip((logo.max(2) - .06) / .25, 0, 1); lg = np.repeat(logo.mean(2, keepdims=True), 3, 2)
LS = int(min(W, H) * .8); logo_rgb, logo_a = cv2.resize(lg, (LS, LS)), cv2.resize(la, (LS, LS))
L_IN, L_OUT = cfg.get("logo_in", .4), cfg.get("logo_out", 1.7)

DUR = cfg.get("dur", END); NF = int(round(DUR * FPS))
tmp = cfg["out"] + ".v.mp4"
enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                        "-i", "-", "-c:v", "libx264", "-crf", str(cfg.get("crf", 12)), "-preset", "slow", "-tune", "film",
                        "-pix_fmt", "yuv420p", tmp], stdin=subprocess.PIPE)
starts = np.array([s[0] for s in segs])
for fi in range(NF):
    tt = fi / FPS
    k = int(np.searchsorted(starts, tt + 1e-6, side="right") - 1); k = min(max(k, 0), len(segs) - 1)
    t0, t1, style, src, st = segs[k]; lt = tt - t0
    img = frames[k][min(int(np.floor(lt * FPS + .5001)), len(frames[k]) - 1)].astype(np.float32) / 255
    if style == "aura" and k in alpha:
        span = min(t1 - t0, cfg.get("aura_len", .42))
        if lt < span:
            grow = min(1, lt / .07)                                 # pops out fast
            fade = 1 - np.clip((lt - span * .55) / (span * .45), 0, 1)  # then dies before the next hit
            c, a_ = ink(dists[k], lt * 9 * .6, cfg.get("ink_reach", 1.1), grow)
            a_ = (a_ * fade)[..., None]; A = alpha[k][..., None]
            img = img * (1 - a_ * (1 - A)) + c[..., None] * a_ * (1 - A)
    if style == "flash" and lt < .2:
        img = img + (1 - img) * cfg.get("flash_amt", .75) * np.exp(-lt / .05)
    if L_IN <= tt < L_OUT:
        p = (tt - L_IN) / (L_OUT - L_IN); op = min(1, p / .25) * min(1, (1 - p) / .2)
        n = int(LS * (0.82 + 0.18 * (1 - (1 - min(p / .4, 1)) ** 3))) // 2 * 2
        lr, lA = cv2.resize(logo_rgb, (n, n)), cv2.resize(logo_a, (n, n))[..., None] * op
        y0, x0 = int(H * .47) - n // 2, W // 2 - n // 2
        y1, x1 = max(y0, 0), max(x0, 0); oy, ox = y1 - y0, x1 - x0
        hh, ww = min(n - oy, H - y1), min(n - ox, W - x1)
        img[y1:y1 + hh, x1:x1 + ww] = img[y1:y1 + hh, x1:x1 + ww] * (1 - lA[oy:oy + hh, ox:ox + ww]) + lr[oy:oy + hh, ox:ox + ww] * lA[oy:oy + hh, ox:ox + ww]
    fo = cfg.get("fade_out", .5)
    if tt > DUR - fo:
        img *= max(0, (DUR - tt) / fo)
    enc.stdin.write((np.clip(img, 0, 1) * 255 + .5).astype(np.uint8).tobytes())
enc.stdin.close(); enc.wait()
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-i", cfg["song"], "-filter_complex",
                f"[1:a]atrim=0:{DUR},asetpts=PTS-STARTPTS,afade=t=out:st={DUR - .4}:d=0.4[a]", "-map", "0:v", "-map", "[a]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-shortest", "-movflags", "+faststart", cfg["out"]], check=True)
os.remove(tmp); print("wrote", cfg["out"], f"{DUR:.2f}s")
