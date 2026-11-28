#!/usr/bin/env python3
"""Medusa Ink, an exact copy of the user's bike edit (CapCut "Medusa Ink").
How it's built (studied at pixel level):
  * the ink sits BEHIND the subject (a duplicate of the cutout goes underneath, the subject stays on top)
  * glow field = blurred silhouette, domain-warped by noise and broken up by ridge noise
  * the field is gradient-mapped into HARD colour bands (high -> low):
      white veins -> lavender -> blue-purple fill -> thin magenta -> red/orange rim -> nothing
  * the white veins are noise ridges inside the purple (lightning look); the red rim is the outer edge
  * it re-boils every frame and grows in over ~2 frames
usage: python3 medusa.py --bg clip.mp4 --sticker "cut/%04d.png" --out out.mp4 [--start 0.6] [--preset purple|orange]
"""
import argparse, subprocess
import numpy as np, cv2
from aura import probe, reader

PRESETS = {  # band colours high -> low  (RGB)
    "purple": [(240, 234, 255), (182, 162, 252), (98, 62, 232), (214, 62, 196), (246, 64, 44)],
    "orange": [(255, 248, 205), (255, 214, 64), (255, 128, 0), (238, 74, 10), (190, 30, 10)],
}
#          level thresholds for the bands above (field value 0..1)
LEVELS = [0.80, 0.68, 0.30, 0.22, 0.14]


def fbm(h, w, scale, seed, oct_=3):
    r = np.random.default_rng(seed); acc = np.zeros((h, w), np.float32); amp = 1; tot = 0
    for o in range(oct_):
        s = max(2, int(scale / 2 ** o))
        g = r.random((h // s + 2, w // s + 2)).astype(np.float32)
        acc += cv2.resize(g, (w, h), interpolation=cv2.INTER_CUBIC) * amp; tot += amp; amp *= .5
    return acc / tot


class Anim:
    """smoothly animated noise: blends between keyframes"""
    def __init__(self, h, w, scale, seed, n=10, oct_=3):
        self.k = [fbm(h, w, scale, seed * 100 + i, oct_) for i in range(n)]
    def at(self, t):
        i = int(t); f = t - i; f = f * f * (3 - 2 * f)
        return self.k[i % len(self.k)] * (1 - f) + self.k[(i + 1) % len(self.k)] * f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bg", required=True); ap.add_argument("--sticker", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--preset", default="purple", choices=PRESETS)
    ap.add_argument("--mono", action="store_true",
                    help="user's B&W car-edit look: black ink hugging the car, white cloudy ink outside, soft smudged edges")
    ap.add_argument("--colors", help="custom 5 band colours hex high->low, comma separated")
    ap.add_argument("--reach", type=float, default=1.0, help="how far the ink spreads (1 = like the ref)")
    ap.add_argument("--speed", type=float, default=1.0, help="boil speed")
    ap.add_argument("--start", type=float, default=0); ap.add_argument("--end", type=float, default=1e9)
    ap.add_argument("--grow", type=float, default=0.07)
    ap.add_argument("--seed", type=int, default=5)
    ap.add_argument("--hide-sticker", action="store_true")
    a = ap.parse_args()

    W, H, fps, _ = probe(a.bg)
    k = min(W, H) / 1080          # scale: ref was 1080 wide
    sw, sh = W // 2, H // 2       # compute at half res, upscale with nearest-ish for crisp bands
    ks = k / 2
    cols = PRESETS[a.preset]
    if a.colors:
        cols = [tuple(int(c.strip().lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) for c in a.colors.split(",")]
    cols = np.array(cols, np.float32) / 255
    wx, wy = Anim(sh, sw, 70 * ks, a.seed + 1), Anim(sh, sw, 70 * ks, a.seed + 2)
    body = Anim(sh, sw, 45 * ks, a.seed + 3)
    ridge_n = Anim(sh, sw, 60 * ks, a.seed + 4, oct_=2)
    fine_n = Anim(sh, sw, 16 * ks, a.seed + 5, oct_=4)
    micro_n = Anim(sh, sw, 5 * ks, a.seed + 6, oct_=2)
    gx, gy = np.meshgrid(np.arange(sw, dtype=np.float32), np.arange(sh, dtype=np.float32))
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(fps), "-i", "-", "-i", a.bg, "-map", "0:v", "-map", "1:a?", "-c:v", "libx264",
                            "-crf", "10", "-preset", "slow", "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest",
                            "-movflags", "+faststart", a.out], stdin=subprocess.PIPE)
    is_img = a.sticker.lower().endswith((".png", ".jpg", ".webp"))
    for i, (bg, st) in enumerate(zip(reader(a.bg, W, H, "rgb24", 3), reader(a.sticker, W, H, "rgba", 4, loop_image=is_img))):
        t = i / fps
        out = bg.astype(np.float32) / 255
        alpha = st[..., 3].astype(np.float32) / 255
        if a.start <= t < a.end:
            tt = (t - a.start) * 9 * a.speed
            g = min(1.0, (t - a.start) / max(a.grow, 1e-3)); g = 1 - (1 - g) ** 2.2   # ease-out creep (bleed)
            m = cv2.resize(alpha, (sw, sh), interpolation=cv2.INTER_AREA)
            # distance outward from the duplicate's edges (ink lives in a band hugging the edges, behind the subject)
            d = cv2.distanceTransform((m < .5).astype(np.uint8), cv2.DIST_L2, 5)
            amp = 14 * ks * max(a.reach, 1.0) * (1.25 if a.mono else 1.0)
            dx, dy = (wx.at(tt) - .5) * 2 * amp, (wy.at(tt) - .5) * 2 * amp
            d = cv2.remap(d, gx + dx, gy + dy, cv2.INTER_LINEAR, borderValue=1e4)
            b = body.at(tt * .8)
            R = 42 * ks * a.reach * np.clip((b - .42) * 3.2, 0, 2.2) * g + 1e-3   # variable reach, 0 = gap
            v = 1 - d / R                                         # 1 at the edge -> 0 at the ink boundary
            rn = ridge_n.at(tt * 1.2)
            ridge = 1 - np.abs(rn - .5) * 2
            idx = np.full(v.shape, -1, np.int32)
            idx[v > 0] = 4                       # red/orange rim
            idx[v > .17] = 3                     # magenta
            idx[v > .26] = 2                     # blue-purple fill
            # white veins = warped contour lines running along the edges (lightning look) + a few noise ridges
            cl = np.abs(v - (.62 + (rn - .5) * .35))
            vein = ((cl < .07) | (ridge > .93)) & (v > .3)
            halo = ((cl < .13) | (ridge > .86)) & (v > .26)
            idx[halo] = 1                        # lavender around veins
            idx[vein] = 0                        # white vein
            if a.mono:  # B&W car-edit version: black core band, white cloud band outside, smudged edges
                fn = fine_n.at(tt * 1.5)
                Rm = 42 * ks * a.reach * np.clip((b - .38) * 3.4, 0, 2.6) * g + 1e-3  # gaps + long bleed fingers
                vm = 1 - d / Rm + (fn - .5) * .55 + (micro_n.at(tt * 2) - .5) * .3   # cauliflower / cloud edge
                shade = .62 + .38 * np.clip((ridge_n.at(tt) - .25) * 2, 0, 1)   # cloudy grey shading
                grey = np.full(v.shape, -1, np.float32)
                cloud = vm > 0.0
                grey[cloud] = shade[cloud]                                    # white/grey cloud ink
                sp = cloud & (vm < .55) & (fn < .25)
                grey[sp] = .06                                                # black specks in the white
                blk = (vm > .5) & (body.at(tt * 1.7 + 3) > .45)               # broken black blobs at the car
                grey[blk] = .04
                grey[blk & (fn > .8)] = .85                                   # white breaking into the black
                ink = (grey >= 0).astype(np.float32)
                col = np.repeat(np.clip(grey, 0, 1)[..., None], 3, 2)
                col = cv2.GaussianBlur(col, (0, 0), .7); ink = cv2.GaussianBlur(ink, (0, 0), .7)
                col = col / np.maximum(ink[..., None], 1e-3)
            else:
                ink = (idx >= 0).astype(np.float32)
                col = cols[np.clip(idx, 0, len(cols) - 1)]
            col = cv2.resize(col, (W, H), interpolation=cv2.INTER_LINEAR if a.mono else cv2.INTER_NEAREST)
            ink = cv2.resize(ink, (W, H), interpolation=cv2.INTER_LINEAR)
            ink = cv2.GaussianBlur(ink, (0, 0), .6)[..., None]
            out = out * (1 - ink) + col * ink
        if not a.hide_sticker:  # subject back on top -> ink is BEHIND it
            sa = alpha[..., None]
            out = out * (1 - sa) + st[..., :3].astype(np.float32) / 255 * sa
        enc.stdin.write((np.clip(out, 0, 1) * 255).astype(np.uint8).tobytes())
    enc.stdin.close(); enc.wait()


if __name__ == "__main__":
    main()
