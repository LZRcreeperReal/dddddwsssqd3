#!/usr/bin/env python3
"""Car edit builder v2 (H7 style, aggressive + clean).
Transitions copied from the user's edit:
  "ink"     = aura transition: next shot's car revealed through a growing ragged ink mask with a white torn
              fringe over the current shot, finished by a radial zoom-blur whip onto the beat
  "preview" = next shot's car cut out, fades in over the current shot as a glowing white silhouette that
              settles to normal tone, then hard cut (user's last 2 transitions)
Shots: [src, start, beats, flags] flags: "aura" (src is a pre-rendered aura clip, no regrade),
       "ink" / "preview" = transition INTO this shot.
usage: python3 car_edit2.py cfg.json
"""
import json, os, subprocess, sys
import numpy as np, cv2

cfg = json.load(open(sys.argv[1]))
W, H = cfg.get("size", [1080, 1920])
FPS = 30
BEAT = 60 / cfg["bpm"]
GRADE = cfg.get("grade", "hue=s=0,curves=preset=medium_contrast")
SHARP = cfg.get("sharp", "unsharp=5:5:0.45:3:3:0")
T_INK, T_PRE = cfg.get("t_ink", 0.42), cfg.get("t_preview", 0.45)
CACHE = cfg.get("cache", os.path.dirname(os.path.abspath(cfg["out"])) + "/cache")
os.makedirs(CACHE, exist_ok=True)
rng = np.random.default_rng(5)


def subject_cy(src, t):
    """vertical centre (0-1) of the car in a vertical clip, for landscape crops"""
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(t, 0):.3f}", "-i", src, "-frames:v", "1",
                        "-vf", "scale=540:960", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    img = np.frombuffer(p.stdout, np.uint8).reshape(960, 540, 3)
    a = cutout(img, f"cy_{os.path.basename(src)}_{t:.2f}", size=(540, 960))
    ys = np.where(a.max(1) > .5)[0]
    return float((ys.min() + ys.max()) / 2 / 960) if len(ys) else 0.5


_fps = {}
def _src_fps(src):
    if src not in _fps:
        o = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=r_frame_rate",
                            "-of", "csv=p=0", src], capture_output=True, text=True).stdout.strip()
        n, d = o.split("/"); _fps[src] = float(n) / float(d)
    return _fps[src]


_dims = {}
def src_dims(src):
    if src not in _dims:
        o = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", src], capture_output=True, text=True).stdout.strip().split(",")
        _dims[src] = (int(o[0]), int(o[1]))
    return _dims[src]


def grab(src, start, dur, grade=True, cy=None):
    sw_, sh_ = src_dims(src)
    if W > H and sh_ > sw_:  # landscape output from a VERTICAL clip: crop a band centred on the car
        cy = subject_cy(src, start + dur / 2) if cy is None else cy
        geo = f"scale={W}:-2:flags=lanczos,crop={W}:{H}:0:'min(max(ih*{cy:.3f}-{H}/2,0),ih-{H})'"
    else:
        geo = f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}"
    rate = _src_fps(src)
    # 24fps sources: motion-interpolate to 30 (plain fps= repeats every 4th frame = visible stutter/freeze)
    tfps = f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1:scd=none" if abs(rate - FPS) > 1.5 and rate < FPS else f"fps={FPS}"
    vf = f"{tfps},{geo},{SHARP}" + ("," + GRADE if grade else "")
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(start, 0):.3f}", "-i", src, "-t", f"{dur + .3:.3f}",
                        "-an", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
    a = np.frombuffer(p.stdout, np.uint8).reshape(-1, H, W, 3)
    while len(a) > 2 and np.abs(a[0].astype(np.int16) - a[1]).mean() < 0.4:  # drop held first frames (no hold on the cut)
        a = a[1:]
    n = int(round(dur * FPS))
    if len(a) < n + 3:
        a = np.concatenate([a, np.repeat(a[-1:], n + 3 - len(a), 0)])
    return a[:n + 3]  # a few spare frames: frame index rounding must never hold the last frame


def cutout(img_u8, key, size=None):
    """alpha (0-1) of ONLY the main car (detector + refine), cached"""
    fn = f"{CACHE}/car_{key}.png"
    if not os.path.exists(fn):
        from car_cut import car_alpha
        cv2.imwrite(fn, (car_alpha(img_u8) * 255).astype(np.uint8))
    a = cv2.imread(fn, cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255
    return cv2.resize(a, size or (W, H))


def smooth_noise(scale, seed):
    r = np.random.default_rng(seed)
    g = r.random((H // scale + 2, W // scale + 2)).astype(np.float32)
    return cv2.resize(g, (W, H), interpolation=cv2.INTER_CUBIC)


def radial_blur(img, amount):
    if amount <= 0.01:
        return img
    acc = img.copy(); n = 8
    for k in range(1, n):
        z = 1 + amount * 0.12 * k / n
        M = np.array([[z, 0, (1 - z) * W / 2], [0, z, (1 - z) * H / 2]], np.float32)
        acc += cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return acc / n


# ---------------- build shots ----------------
intro = cfg["intro_dur"]
# ---- pre-pass: car cutouts first (cutout models need ~9GB, so do them before holding every frame in RAM)
_need = []
for src, start, beats, flags, *_x in cfg["shots"]:
    if "preview" in flags.split() or "auratr" in flags.split() or "kfink" in flags.split():
        key = f"{os.path.basename(src)}_{start:.2f}"
        if not os.path.exists(f"{CACHE}/car_{key}.png"):
            _need.append((src, start, key))
if _need:
    from car_cut import car_alpha_batch
    _imgs = [grab(src, start, 1.0 / FPS, grade=True)[0] for src, start, key in _need]
    for (src, start, key), al in zip(_need, car_alpha_batch(_imgs)):
        cv2.imwrite(f"{CACHE}/car_{key}.png", (al * 255).astype(np.uint8))
    del _imgs

# grab all shots in PARALLEL (minterpolate is single-threaded -> big speedup)
from concurrent.futures import ThreadPoolExecutor
_jobs = []; _t = 0.0
for k, (src, start, beats, flags, *_x) in enumerate(cfg["shots"]):
    _d = beats * BEAT if beats > 0 else -beats; _t1 = _t + _d
    _pre = T_INK if "ink" in flags.split() else 0.0
    _js = (_x[0].get("jump_skip") if _x and isinstance(_x[0], dict) else None) or cfg.get("jump_skip", 0.8)
    _ex = _js * (_d / BEAT + 2) if "jump" in flags.split() else 0.0
    _jobs.append((src, start - _pre, _pre + (round(_t1 * FPS) - round(_t * FPS)) / FPS + _ex, "aura" not in flags.split(),
                  cfg.get("cy", {}).get(str(k))))
    _t = _t1
with ThreadPoolExecutor(cfg.get("grab_threads", 6)) as _ex_:
    _grabbed = list(_ex_.map(lambda j: grab(j[0], j[1], j[2], grade=j[3], cy=j[4]), _jobs))

shots = []  # dict(frames, t0, t1, flags, alpha_for_transition)
t = 0.0
for k, (src, start, beats, flags, *_x) in enumerate(cfg["shots"]):
    dur = beats * BEAT if beats > 0 else -beats  # negative beats = seconds
    t1 = t + dur
    pre = T_INK if "ink" in flags.split() else 0.0
    cy = cfg.get("cy", {}).get(str(k))
    jump = "jump" in flags.split()
    jskip = (_x[0].get("jump_skip") if _x and isinstance(_x[0], dict) else None) or cfg.get("jump_skip", 0.8)
    extra = jskip * (dur / BEAT + 2) if jump else 0.0
    fr = _grabbed[k]
    a = None
    if "ink" in flags.split():
        a = (fr[int(pre * FPS * .5)], f"{os.path.basename(src)}_{start - pre / 2:.2f}")
    if "preview" in flags.split() or "auratr" in flags.split() or "kfink" in flags.split():
        a = (fr[0], f"{os.path.basename(src)}_{start:.2f}")
    tkf = _x[0].get("tkf") if _x and isinstance(_x[0], dict) else None
    shots.append(dict(fr=fr, t0=t, t1=t1, pre=pre, flags=flags, a=a, jump=jump, jskip=jskip, tkf=tkf))
    t = t1
DUR = t
NF = int(round(DUR * FPS))
# cut out the cars in one batch (detector pass, then refine pass -> fits in memory)
todo = [sh for sh in shots if sh["a"] is not None and not os.path.exists(f"{CACHE}/car_{sh['a'][1]}.png")]
if todo:
    from car_cut import car_alpha_batch
    for sh, al in zip(todo, car_alpha_batch([sh["a"][0] for sh in todo])):
        cv2.imwrite(f"{CACHE}/car_{sh['a'][1]}.png", (al * 255).astype(np.uint8))
for sh in shots:
    if sh["a"] is not None:
        sh["a"] = cutout(sh["a"][0], sh["a"][1])

# logo
logo = cv2.cvtColor(cv2.imread(cfg["logo"]), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
la = np.clip((logo.max(2) - 0.06) / 0.25, 0, 1)
lg = np.repeat(logo.mean(2, keepdims=True), 3, 2) if cfg.get("logo_grey", True) else logo
LS = int(min(W, H) * cfg.get("logo_scale", .8))
logo_rgb, logo_a = cv2.resize(lg, (LS, LS), interpolation=cv2.INTER_AREA), cv2.resize(la, (LS, LS), interpolation=cv2.INTER_AREA)
L_IN, L_OUT = cfg.get("logo_in", 0.5), cfg.get("logo_out", 2.1)

noise_lo = [smooth_noise(90, s) for s in range(3)]
# aura transition (user's version): 2 boiling layers at different speeds, outer WHITE, inner BLACK (tinier)
_aw = [smooth_noise(14, 100 + s) for s in range(6)]   # outer layer noise keys (fast)
_ab = [smooth_noise(22, 200 + s) for s in range(6)]   # inner layer noise keys (slow)
_ah = [smooth_noise(5, 300 + s) for s in range(6)]    # fine jagged detail


def _key(keys, t, speed):
    x = t * speed; i = int(x); f = x - i
    return keys[i % len(keys)] * (1 - f) + keys[(i + 1) % len(keys)] * f


def hblur(img, k):
    k = int(k) | 1
    return img if k < 3 else cv2.blur(img, (k, 1))


T_AUR = cfg.get("t_auratr", BEAT)

# ---- "kfink": the user's CapCut keyframe transition (copied from their timeline screenshots)
# overlay = next shot's car cutout + B&W medusa ink behind it. kf1 off-screen right -> (Cubic Out) -> kf2 right of
# centre & bigger -> (Cubic In) -> kf3 = exactly where the car sits in the next shot -> hard cut on the beat.
T_KF = cfg.get("t_kfink", BEAT)
KF = cfg.get("kf", [[0.0, 0.80, 0.0, 1.15], [0.30, 0.15, 0.0, 1.15], [1.0, 0.0, 0.0, 1.0]])  # [p, dx/W, dy/H, scale]
_ink = {}


def _ink_setup():
    from medusa import Anim
    sw, sh = W // 2, H // 2; ks = min(W, H) / 1080 / 2
    gx, gy = np.meshgrid(np.arange(sw, dtype=np.float32), np.arange(sh, dtype=np.float32))
    _ink.update(sw=sw, sh=sh, ks=ks, gx=gx, gy=gy, wx=Anim(sh, sw, 70 * ks, 11), wy=Anim(sh, sw, 70 * ks, 12),
                body=Anim(sh, sw, 45 * ks, 13), ridge=Anim(sh, sw, 60 * ks, 14, oct_=2),
                fine=Anim(sh, sw, 16 * ks, 15, oct_=4), micro=Anim(sh, sw, 5 * ks, 16, oct_=2))


def mono_ink(dist, tt, reach):
    """B&W ink (approved look): black blobs at the car, white/grey cloud ink bleeding out. dist = half-res"""
    I = _ink; ks = I["ks"]
    amp = 14 * ks * max(reach, 1) * 1.25
    dx, dy = (I["wx"].at(tt) - .5) * 2 * amp, (I["wy"].at(tt) - .5) * 2 * amp
    d = cv2.remap(dist, I["gx"] + dx, I["gy"] + dy, cv2.INTER_LINEAR, borderValue=1e4)
    b = I["body"].at(tt * .8); fn = I["fine"].at(tt * 1.5)
    Rm = 42 * ks * reach * np.clip((b - .38) * 3.4, 0, 2.6) + 1e-3
    vm = 1 - d / Rm + (fn - .5) * .55 + (I["micro"].at(tt * 2) - .5) * .3
    shade = .62 + .38 * np.clip((I["ridge"].at(tt) - .25) * 2, 0, 1)
    grey = np.full(d.shape, -1, np.float32)
    cloud = vm > 0; grey[cloud] = shade[cloud]
    grey[cloud & (vm < .55) & (fn < .25)] = .06
    blk = (vm > .5) & (I["body"].at(tt * 1.7 + 3) > .45); grey[blk] = .04; grey[blk & (fn > .8)] = .85
    ink = (grey >= 0).astype(np.float32)
    col = cv2.GaussianBlur(np.clip(grey, 0, 1), (0, 0), .7); ink = cv2.GaussianBlur(ink, (0, 0), .7)
    col = col / np.maximum(ink, 1e-3)
    return cv2.resize(col, (W, H), interpolation=cv2.INTER_LINEAR), cv2.resize(ink, (W, H), interpolation=cv2.INTER_LINEAR)


DIRS = cfg.get("kf_dirs", [0, 180, 270, 45, 135, 90, 225, 315])  # entry angle per transition (0=from right)


def kf_for(idx):
    """enter from a different angle each time, overshoot PAST the target to the opposite side, settle on it"""
    a = np.deg2rad(DIRS[idx % len(DIRS)]); ux, uy = np.cos(a), -np.sin(a)
    o = cfg.get("kf_overshoot", .15)
    s_ = cfg.get("kf_scale", 1.15)
    return [[0.0, ux * .85, uy * .85, s_], [0.30, -ux * o, -uy * o, s_], [1.0, 0.0, 0.0, 1.0]]


def _kf_at(p, KF=KF):
    for (p0, *a0), (p1, *a1) in zip(KF[:-1], KF[1:]):
        if p <= p1 or (p1 == KF[-1][0]):
            u = np.clip((p - p0) / max(p1 - p0, 1e-6), 0, 1)
            e = 1 - (1 - u) ** 3 if p0 == KF[0][0] else u ** 3     # Cubic Out, then Cubic In
            return [x0 + (x1 - x0) * e for x0, x1 in zip(a0, a1)]
    return KF[-1][1:]
noise_hi = smooth_noise(6, 11)


BEAT0 = cfg.get("beat0", intro % BEAT)  # song beat grid phase


def frame_of(s, tt):
    st = tt - s["t0"] + s["pre"]
    if s.get("jump"):  # jump cut: on every song beat the clip skips ahead jump_skip seconds
        nb = int(np.floor((tt - BEAT0) / BEAT + 1e-6)) - int(np.floor((s["t0"] - BEAT0) / BEAT + 1e-6))
        st += s.get("jskip", cfg.get("jump_skip", 0.8)) * max(nb, 0)
    i = int(np.floor(st * FPS + 0.5001))  # consistent rounding (round() is half-to-even -> dup/skip frames)
    if i >= len(s["fr"]) + 1:
        print(f"WARNING freeze: shot at {s['t0']:.2f}s ran out of frames ({i}/{len(s['fr'])})")
    return s["fr"][min(max(i, 0), len(s["fr"]) - 1)].astype(np.float32) / 255


enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                        "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", str(cfg.get("crf", 10)), "-preset", "slower", "-tune", "film", "-profile:v", "high",
                        "-pix_fmt", "yuv420p", cfg["out"] + ".v.mp4"], stdin=subprocess.PIPE)
NBLUR = [cfg.get("kf_blur_samples", 8)]
KF_ACTIVE = [False]
def render_frame(fi):
    KF_ACTIVE[0] = False
    tt = fi / FPS
    k = max(j for j, s in enumerate(shots) if s["t0"] <= tt + 0.5 / FPS)  # cut on the NEAREST frame (±16ms), not the next
    s = shots[k]
    img = frame_of(s, tt)
    lt = tt - s["t0"]
    nxt = shots[k + 1] if k + 1 < len(shots) else None

    # ---- outgoing transitions (drawn over the tail of the current shot)
    if nxt is not None and "ink" in nxt["flags"].split() and tt >= nxt["t0"] - T_INK:
        p = (tt - (nxt["t0"] - T_INK)) / T_INK
        nimg = frame_of(nxt, tt)
        A = cv2.GaussianBlur(nxt["a"], (0, 0), 3)
        dist = cv2.distanceTransform((A < .5).astype(np.uint8), cv2.DIST_L2, 5)  # 0 inside the car
        nz = noise_lo[fi % 3] * 0.6 + noise_lo[(fi + 1) % 3] * 0.4
        d = dist + (nz - .5) * 260 + (noise_hi - .5) * 60
        R = -60 + (p ** 1.6) * 1500
        mask = np.clip((R - d) / 6, 0, 1)
        fringe = np.clip(1 - np.abs(d - R + 14) / 14, 0, 1) * (noise_hi > .42)  # white torn edge
        img = img * (1 - mask[..., None]) + nimg * mask[..., None]
        img = img + (1 - img) * fringe[..., None] * 0.95
        if p > .72:  # radial whip blur onto the beat
            img = radial_blur(img, (p - .72) / .28 * 1.6)
    if nxt is not None and "preview" in nxt["flags"].split() and tt >= nxt["t0"] - T_PRE - 0.5 / FPS:
        p = (tt - (nxt["t0"] - T_PRE)) / T_PRE
        n0 = nxt["fr"][0].astype(np.float32) / 255
        A = nxt["a"] * min(1, p / cfg.get("preview_pop", 0.08))   # pops in almost instantly (like the ref)
        tone = np.clip((p - .12) / .7, 0, 1)
        obj = 1 - (1 - n0) * tone  # pure white cut-out -> fades back to the real tone before the cut
        glow = cv2.GaussianBlur(nxt["a"], (0, 0), 14)[..., None] * (1 - tone) * .35 * min(1, p / .08)
        img = img + (1 - img) * glow
        img = img * (1 - A[..., None]) + obj * A[..., None]

    TK = (nxt or {}).get("tkf") or T_KF
    if nxt is not None and "kfink" in nxt["flags"].split() and tt >= nxt["t0"] - TK - 0.5 / FPS:
        KF_ACTIVE[0] = True
        if not _ink:
            _ink_setup()
        if "kf_static" not in nxt:
            A = nxt["a"]; car = nxt["fr"][0].astype(np.float32) / 255
            ah = cv2.resize(A, (W // 2, H // 2), interpolation=cv2.INTER_AREA)
            ys, xs = np.nonzero(A > .5)
            nxt["kf_static"] = dict(A=A, car=car, dist=cv2.distanceTransform((ah < .5).astype(np.uint8), cv2.DIST_L2, 5),
                                    c=(float(xs.mean()) if len(xs) else W / 2, float(ys.mean()) if len(ys) else H / 2))
        K = nxt["kf_static"]
        if "kfp" not in nxt:
            nxt["kfp"] = kf_for(sum(1 for q in shots[:k + 1] if "kfink" in q["flags"].split()))
        t_in = tt - (nxt["t0"] - TK)
        icol, ia = mono_ink(K["dist"], t_in * 9 * cfg.get("ink_speed", .35), cfg.get("ink_reach", 1.0))
        A = K["A"][..., None]; ia = ia[..., None]
        P = K["car"] * A + icol[..., None] * ia * (1 - A)          # premultiplied sticker: car on top of its ink
        Pa = A + ia * (1 - A)
        acc = np.zeros_like(P); acca = np.zeros_like(Pa); n = NBLUR[0]
        for j in range(n):  # motion blur over one frame of shutter
            p = np.clip((t_in + ((j + .5) / n - .5) / FPS) / TK, 0, 1)
            dxw, dyh, sc = _kf_at(p, nxt["kfp"])
            cx, cy = K["c"]
            M = np.float32([[sc, 0, (1 - sc) * cx + dxw * W], [0, sc, (1 - sc) * cy + dyh * H]])
            acc += cv2.warpAffine(P, M, (W, H), flags=cv2.INTER_LINEAR)
            acca += cv2.warpAffine(Pa, M, (W, H), flags=cv2.INTER_LINEAR)[..., None]
        acc /= n; acca /= n
        img = img * (1 - acca) + acc
    if nxt is not None and "auratr" in nxt["flags"].split() and tt >= nxt["t0"] - T_AUR:
        lt2 = tt - (nxt["t0"] - T_AUR); p = lt2 / T_AUR
        n0 = nxt["fr"][0].astype(np.float32) / 255
        A = nxt["a"]
        dist = cv2.distanceTransform((A < .5).astype(np.uint8), cv2.DIST_L2, 5)
        tb = np.floor(lt2 * FPS / 2) * 2 / FPS  # boil every 2 frames (capcut feel)
        nw, nb, nh = _key(_aw, tb, 9.0), _key(_ab, tb, 4.0), _key(_ah, tb, 12.0)
        R1, R2 = W * cfg.get("aura_outer", .05), W * cfg.get("aura_inner", .028)
        outer = (dist < R1 * (0.35 + 1.1 * nw) * (0.75 + 0.5 * nh)).astype(np.float32)
        inner = (dist < R2 * (0.4 + 1.0 * nb) * (0.8 + 0.4 * nh)).astype(np.float32)
        outer *= (nh > .3) | (dist < R2)  # torn, patchy white fringe
        st = np.ones_like(img)  # sticker: white layer, black layer on top, car on top
        st = st * (1 - inner[..., None]) + (n0 * 0.18) * inner[..., None]
        st = st * (1 - A[..., None]) + n0 * A[..., None]
        sa = np.clip(np.maximum(np.maximum(outer, inner), A), 0, 1)
        e_in, e_out = cfg.get("aura_in", 0.16), cfg.get("aura_out", 0.18)
        if p < e_in:  # slides in fast with motion blur
            q = 1 - p / e_in; dx = int(W * .35 * q * q)
            M = np.float32([[1, 0, dx], [0, 1, 0]])
            st, sa = cv2.warpAffine(st, M, (W, H)), cv2.warpAffine(sa, M, (W, H))
            kb = 8 + 140 * q
            st, sa = hblur(st * sa[..., None], kb), hblur(sa, kb)
            st = st / np.maximum(sa[..., None], 1e-3)
        elif p > 1 - e_out:  # smears out into the cut
            q = (p - (1 - e_out)) / e_out; kb = 10 + 160 * q
            st, sa = hblur(st * sa[..., None], kb), hblur(sa, kb) * (1 - .35 * q)
            st = st / np.maximum(sa[..., None], 1e-3)
        img = img * (1 - sa[..., None]) + st * sa[..., None]

    # ---- incoming hit: optional zoom punch / shake / beat pulse (off = clean full frame like the refs)
    if tt >= intro - 1e-6 and (cfg.get("zoom", False) or cfg.get("shake", False)):
        z = 1.0
        if cfg.get("zoom", False):
            z = 1 + 0.12 * np.exp(-lt / 0.09) + 0.035 * np.exp(-((tt - intro) % BEAT) / 0.07)
        sx = sy = rot = 0
        if cfg.get("shake", False) and lt < 0.16:
            q = (0.16 - lt) / 0.16 * (1.8 if abs(s["t0"] - intro) < 1e-3 else 1)
            sx, sy, rot = rng.uniform(-1, 1) * 26 * q, rng.uniform(-1, 1) * 26 * q, rng.uniform(-1, 1) * 1.6 * q
        M = cv2.getRotationMatrix2D((W / 2, H / 2), rot, z); M[0, 2] += sx; M[1, 2] += sy
        img = cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
    # ---- flashes: on the drop, and (flash_every=2) on the in-between beats where a cut used to be
    if tt >= intro - 1.5 / FPS:
        kb = int(round((tt - intro) / BEAT)); dt = tt - (intro + kb * BEAT)
        fe = cfg.get("flash_every", 0)
        hit = (kb == 0 and cfg.get("flash_drop", True)) or (fe and kb > 0 and kb % fe == fe // 2 and kb % fe != 0)
        if hit and -1.0 / FPS <= dt < 0.2:
            peak = 0.85 if kb == 0 else cfg.get("flash_amt", 0.7)
            amt = peak * (0.5 if dt < 0 else np.exp(-dt / cfg.get("flash_decay", 0.055)))
            img = img + (1 - img) * amt
    # ---- logo fade + zoom (intro)
    if L_IN <= tt < L_OUT:
        p = (tt - L_IN) / (L_OUT - L_IN)
        op = min(1, p / .25) * min(1, (1 - p) / .2)
        sc = 0.82 + 0.18 * (1 - (1 - min(p / .4, 1)) ** 3)
        n = int(LS * sc) // 2 * 2
        lr, la_ = cv2.resize(logo_rgb, (n, n)), cv2.resize(logo_a, (n, n))[..., None] * op
        y0, x0 = int(H * .45) - n // 2, W // 2 - n // 2
        img[y0:y0 + n, x0:x0 + n] = img[y0:y0 + n, x0:x0 + n] * (1 - la_) + lr * la_
    # ---- fade to black at the end (like the ref)
    fo = cfg.get("fade_out", .45)
    if tt > DUR - fo:
        img = img * max(0, (DUR - tt) / fo)
    return img
enc2 = None
if cfg.get("out_noblur"):
    enc2 = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", str(cfg.get("crf", 10)), "-preset", "slower", "-tune", "film", "-profile:v", "high", "-pix_fmt", "yuv420p", cfg["out_noblur"] + ".v.mp4"], stdin=subprocess.PIPE)
for fi in range(NF):
    NBLUR[0] = cfg.get("kf_blur_samples", 8)
    img = render_frame(fi)
    enc.stdin.write((np.clip(img, 0, 1) * 255 + .5).astype(np.uint8).tobytes())
    if enc2:
        if KF_ACTIVE[0]:
            NBLUR[0] = 1; img = render_frame(fi)
        enc2.stdin.write((np.clip(img, 0, 1) * 255 + .5).astype(np.uint8).tobytes())
if enc2:
    enc2.stdin.close(); enc2.wait()
enc.stdin.close(); enc.wait()

revs = [(sh, c) for sh, c in zip(shots, cfg["shots"]) if "rev" in c[3].split()]
inputs = ["-i", cfg["out"] + ".v.mp4", "-i", cfg["song"]]
rd = cfg.get("rev_dur", 2.3)
duck = "+".join(f"between(t,{sh['t0']:.3f},{sh['t0'] + rd - .3:.3f})" for sh, _ in revs) or "0"
fc = (f"[1:a]atrim=0:{DUR},asetpts=PTS-STARTPTS,"
      f"volume='{cfg.get('song_gain', 1.0)}*if({duck},{cfg.get('rev_duck', .55)},1)':eval=frame[s0];")
mixes = ["[s0]"]
for j, (sh, c) in enumerate(revs):  # car audio keeps playing under the next cuts, loud
    extra = c[4] if len(c) > 4 else {}
    rsrc = extra.get("rev_src", c[0]); rs = extra.get("rev_start", c[1] + cfg.get("rev_offset", 0.0))
    inputs += ["-ss", f"{rs:.3f}", "-t", f"{rd:.3f}", "-i", rsrc]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{rs:.3f}", "-t", f"{rd:.3f}", "-i", rsrc, "-vn", "-ac", "1",
                          "-ar", "22050", "-af", "highpass=f=30", "-f", "f32le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    rms_db = 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9)
    g = 10 ** ((cfg.get("rev_target_db", -9.0) - rms_db) / 20)  # boost the rev to a fixed loud level
    print(f"rev {os.path.basename(c[0])}: rms {rms_db:.1f} dB -> gain x{g:.1f}")
    fc += (f"[{2 + j}:a]aresample=48000,highpass=f=30,volume={g:.3f},alimiter=limit=0.97,"
           f"afade=t=in:d=0.02,afade=t=out:st={rd - .45}:d=0.45,adelay={int(sh['t0'] * 1000)}|{int(sh['t0'] * 1000)}[r{j}];")
    mixes.append(f"[r{j}]")
fc += (f"{''.join(mixes)}amix=inputs={len(mixes)}:normalize=0:duration=first,"
       f"alimiter=limit=0.95,afade=t=out:st={DUR - .3}:d=0.3[a]")
for outp in [cfg["out"]] + ([cfg["out_noblur"]] if cfg.get("out_noblur") else []):
    inp = list(inputs); inp[1] = outp + ".v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inp, "-filter_complex", fc,
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-shortest",
                    "-movflags", "+faststart", outp], check=True)
    os.remove(outp + ".v.mp4")
    print("wrote", outp, f"{DUR:.2f}s")

