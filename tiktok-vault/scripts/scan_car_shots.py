#!/usr/bin/env python3
"""Find car-only shots (car visible, NO person) in a long video. prints t area cx cy (step sec)."""
import subprocess, sys, numpy as np, torch, torchvision
torch.set_num_threads(8)
src = sys.argv[1]; step = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
m = torchvision.models.detection.fasterrcnn_mobilenet_v3_large_fpn(weights="DEFAULT").eval()
W, H = 640, 320
p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", src, "-vf", f"fps=1/{step},scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
i = 0
while True:
    b = p.stdout.read(W * H * 3)
    if len(b) < W * H * 3: break
    f = np.frombuffer(b, np.uint8).reshape(H, W, 3)
    with torch.no_grad():
        o = m([torch.from_numpy(f.copy()).permute(2, 0, 1).float() / 255])[0]
    L, S, B = o["labels"].tolist(), o["scores"].tolist(), o["boxes"].tolist()
    person = any(l == 1 and s > .45 for l, s in zip(L, S))
    cars = [bb for l, s, bb in zip(L, S, B) if l in (3, 8) and s > .55]
    if cars and not person:
        x0, y0, x1, y1 = max(cars, key=lambda c: (c[2] - c[0]) * (c[3] - c[1]))
        print(f"{(i + .5) * step:.1f} {((x1-x0)*(y1-y0))/(W*H)*100:.0f} {(x0+x1)/2/W:.2f} {(y0+y1)/2/H:.2f} {min(x0/W,y0/H,1-x1/W,1-y1/H)*100:.0f}", flush=True)
    i += 1
