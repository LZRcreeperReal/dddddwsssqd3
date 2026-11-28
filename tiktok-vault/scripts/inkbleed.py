#!/usr/bin/env python3
"""Ink Bleed (copied from the user's bike edit / CapCut Medusa Ink look).
Flat solid ink blobs that bleed along the subject's shape (partly ON it, partly just outside), each blob with a
thin bright INNER edge line and a thin dark/red OUTER edge line. Small jagged boundaries, boils every 2 frames,
grows in at the start. Several layers can stack (user stacked purple + orange), each with its own speed/size.

usage: python3 inkbleed.py --bg clip.mp4 --sticker "cut/%04d.png" --out out.mp4 \
       --layers "#6b3cff/#e6dcff/#ff3b2f:1:1,#ff6a00/#ffd84a/#c81e00:.7:1.7" --start 0.6
layer = fill/inner_edge/outer_edge : size : speed
"""
import argparse, subprocess
import numpy as np, cv2
from aura import probe, reader, hex2rgb


def noise_keys(h, w, scale, n, seed):
    r = np.random.default_rng(seed)
    return [cv2.resize(r.random((h // scale + 2, w // scale + 2)).astype(np.float32), (w, h),
                       interpolation=cv2.INTER_CUBIC) for _ in range(n)]


def key_at(keys, t):
    i = int(t); f = t - i
    return keys[i % len(keys)] * (1 - f) + keys[(i + 1) % len(keys)] * f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bg", required=True); ap.add_argument("--sticker", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--layers", default="#5b3cff/#efe6ff/#ff3b30:1:1")
    ap.add_argument("--reach", type=float, default=14, help="how far blobs bleed past the edge (px @1080 tall)")
    ap.add_argument("--inside", type=float, default=16, help="how far blobs bleed onto the subject (px @1080 tall)")
    ap.add_argument("--cover", type=float, default=0.6, help="0-1 how much of the band is inked (rest = gaps)")
    ap.add_argument("--edge", type=float, default=2.5, help="edge line thickness px @1080")
    ap.add_argument("--start", type=float, default=0); ap.add_argument("--end", type=float, default=1e9)
    ap.add_argument("--grow", type=float, default=0.18, help="seconds to grow in")
    ap.add_argument("--seed", type=int, default=3)
    a = ap.parse_args()

    W, H, fps, _ = probe(a.bg)
    k = H / 1080
    is_img = a.sticker.lower().endswith((".png", ".jpg", ".webp"))
    layers = []
    for j, spec in enumerate(a.layers.split(",")):
        q = spec.split(":"); cols = q[0].split("/")
        layers.append(dict(fill=np.array(hex2rgb(cols[0]), np.float32) / 255,
                           inner=np.array(hex2rgb(cols[1]), np.float32) / 255,
                           outer=np.array(hex2rgb(cols[2]), np.float32) / 255,
                           size=float(q[1]) if len(q) > 1 else 1.0, speed=float(q[2]) if len(q) > 2 else 1.0,
                           big=noise_keys(H, W, int(36 * k), 8, a.seed + 10 * j),
                           pat=noise_keys(H, W, int(20 * k), 8, a.seed + 10 * j + 1),
                           fine=noise_keys(H, W, max(3, int(7 * k)), 8, a.seed + 10 * j + 2)))
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(fps), "-i", "-", "-i", a.bg, "-map", "0:v", "-map", "1:a?", "-c:v", "libx264",
                            "-crf", "10", "-preset", "slow", "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest",
                            "-movflags", "+faststart", a.out], stdin=subprocess.PIPE)
    e = max(1, int(round(a.edge * k)))
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * e + 1, 2 * e + 1))
    for i, (bg, st) in enumerate(zip(reader(a.bg, W, H, "rgb24", 3), reader(a.sticker, W, H, "rgba", 4, loop_image=is_img))):
        t = i / fps
        out = bg.astype(np.float32) / 255
        if a.start <= t < a.end:
            A = (st[..., 3] > 127).astype(np.uint8)
            gray = cv2.cvtColor(st[..., :3], cv2.COLOR_RGB2GRAY)
            lines = cv2.Canny(cv2.GaussianBlur(gray, (0, 0), 1.6), 40, 110) * cv2.erode(A, np.ones((7, 7), np.uint8))
            outline = cv2.morphologyEx(A, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
            src_lines = ((outline > 0) | (lines > 0)).astype(np.uint8)
            d_src = cv2.distanceTransform(1 - src_lines, cv2.DIST_L2, 5)  # distance to outline or body line
            d_out = cv2.distanceTransform(1 - A, cv2.DIST_L2, 5)
            g = min(1.0, (t - a.start) / max(a.grow, 1e-3)) ** .7
            tb = np.floor(t * fps / 2) * 2 / fps  # boil every 2 frames
            for L in layers:
                ts = tb * 6 * L["speed"]
                nb, npat, nf = key_at(L["big"], ts), key_at(L["pat"], ts * 1.3), key_at(L["fine"], ts * 2)
                rough = (nf - .5) * 8 * k  # small jagged ink edge
                ro = a.reach * k * L["size"] * g * (0.3 + 1.4 * nb) + rough
                ri = a.inside * k * L["size"] * g * (0.3 + 1.4 * (1 - nb)) + rough
                band = (((d_out > 0) & (d_out < ro)) | ((A > 0) & (d_src < ri))).astype(np.uint8)
                band &= (npat + (nf - .5) * .12 > 1 - a.cover).astype(np.uint8)  # gaps -> separate blobs
                band = cv2.medianBlur(band * 255, 5) // 255
                if band.sum() == 0:
                    continue
                inner_core = cv2.erode(band, ker, iterations=1)
                outer_ring = cv2.dilate(band, ker, iterations=1) - band  # thin dark/red line outside
                inner_line = band - inner_core                         # thin bright line inside the edge
                core = inner_core.astype(np.float32)[..., None]
                out = out * (1 - core) + L["fill"] * core
                il = inner_line.astype(np.float32)[..., None]
                out = out * (1 - il) + L["inner"] * il
                ol = outer_ring.astype(np.float32)[..., None]
                out = out * (1 - ol) + L["outer"] * ol
        enc.stdin.write((np.clip(out, 0, 1) * 255).astype(np.uint8).tobytes())
    enc.stdin.close(); enc.wait()


if __name__ == "__main__":
    main()
