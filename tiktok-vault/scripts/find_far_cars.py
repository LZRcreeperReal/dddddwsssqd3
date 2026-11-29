#!/usr/bin/env python3
"""Scan a clip for shots where ONE car is fully in frame with space around it (good for aura/ink transitions).
usage: python3 find_far_cars.py clip.mp4 [step_sec] -> prints t, area%, bbox, margins"""
import subprocess, sys, numpy as np, torch, torchvision
torch.set_num_threads(4)
src = sys.argv[1]; step = float(sys.argv[2]) if len(sys.argv) > 2 else 0.5
m = torchvision.models.detection.fasterrcnn_mobilenet_v3_large_fpn(weights="DEFAULT").eval()
W, H = 960, 540
raw = subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-vf", f"fps=1/{step},scale={W}:{H}", "-f", "rawvideo",
                      "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
fr = np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)
for i, f in enumerate(fr):
    with torch.no_grad():
        o = m([torch.from_numpy(f.copy()).permute(2, 0, 1).float() / 255])[0]
    cars = [(b.tolist(), s.item()) for b, l, s in zip(o["boxes"], o["labels"], o["scores"]) if l.item() in (3, 8) and s > .6]
    if not cars:
        continue
    cars.sort(key=lambda c: -(c[0][2] - c[0][0]) * (c[0][3] - c[0][1]))
    (x0, y0, x1, y1), s = cars[0]
    area = (x1 - x0) * (y1 - y0) / (W * H)
    marg = min(x0 / W, y0 / H, 1 - x1 / W, 1 - y1 / H)
    print(f"{(i + .5) * step:7.2f} area {area*100:5.1f}% margin {marg*100:4.1f}% cx {(x0+x1)/2/W:.2f} cy {(y0+y1)/2/H:.2f} n{len(cars)} s{s:.2f}")
