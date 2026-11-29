#!/usr/bin/env python3
"""Cut out ONLY the main car: Mask R-CNN (COCO 'car') picks the car instance, then bria-rmbg refines the
edges inside that car region (so people/background/other cars never get in).
usage: python3 car_cut.py in.png out.png    (or import car_alpha)"""
import sys
import numpy as np, cv2

_det = _seg = None
CAR, TRUCK = 3, 8


def car_alpha_batch(imgs, refine=True):
    """two passes (detector, then free it, then bria) so both models never sit in memory together"""
    # each model runs in its own process (bria alone peaks ~9GB) so they never share memory
    import tempfile, subprocess, os
    td = tempfile.mkdtemp()
    for k, im in enumerate(imgs):
        cv2.imwrite(f"{td}/{k:04d}.png", cv2.cvtColor(im, cv2.COLOR_RGB2BGR))
    subprocess.run([sys.executable, os.path.abspath(__file__), "--detect", td], check=True)
    ms = [cv2.imread(f"{td}/masks/m{k:04d}.png", cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255 for k in range(len(imgs))]
    if not refine:
        return ms
    subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "cutout_seq.py"),
                    td, td + "/c", "bria-rmbg"], check=True)
    out = []
    for k, (im, m) in enumerate(zip(imgs, ms)):
        if m.max() == 0:  # detector found no car (extreme close-up) -> salient cut only
            m = np.ones(im.shape[:2], np.float32)
        region = cv2.dilate((m > .3).astype(np.uint8), np.ones((25, 25), np.uint8)).astype(np.float32)
        if (m > .5).mean() > .45:  # close-up: the car fills the frame -> trust the salient cut (wheel, exhaust...)
            region = np.ones_like(region)
        a = cv2.imread(f"{td}/c/{k:04d}.png", cv2.IMREAD_UNCHANGED)[..., 3].astype(np.float32) / 255
        a = a * cv2.GaussianBlur(region, (0, 0), 4)
        if a.sum() < .3 * (m > .5).sum():
            a = cv2.GaussianBlur(m, (0, 0), 1.5)
        out.append(np.clip(a, 0, 1))
    _seg = None
    return out


def car_alpha(rgb_u8, refine=True):
    global _det, _seg
    import torch, torchvision
    if _det is None:
        _det = torchvision.models.detection.maskrcnn_resnet50_fpn_v2(weights="DEFAULT").eval()
    h, w = rgb_u8.shape[:2]
    with torch.no_grad():
        out = _det([torch.from_numpy(rgb_u8).permute(2, 0, 1).float() / 255])[0]
    keep = [i for i, (l, s) in enumerate(zip(out["labels"].tolist(), out["scores"].tolist())) if l in (CAR, TRUCK) and s > .5]
    if not keep:
        return np.zeros((h, w), np.float32)
    masks = out["masks"][keep, 0].numpy()
    # main car = biggest & most central-low (the hero car is big and in front)
    def score(i):
        m = masks[i] > .5; ys, xs = np.nonzero(m)
        if len(ys) == 0: return 0
        cx = abs(xs.mean() / w - .5)
        return m.sum() * (1.2 - cx) * float(out["scores"][keep[i]])
    best = max(range(len(keep)), key=score)
    m = masks[best].astype(np.float32)
    if not refine:
        return m
    from rembg import new_session, remove
    from PIL import Image
    _seg = _seg or new_session("bria-rmbg")
    region = cv2.dilate((m > .3).astype(np.uint8), np.ones((25, 25), np.uint8)).astype(np.float32)
    a = np.array(remove(Image.fromarray(rgb_u8), session=_seg))[..., 3].astype(np.float32) / 255
    a = a * cv2.GaussianBlur(region, (0, 0), 4)
    if a.sum() < .3 * (m > .5).sum():  # refinement lost the car -> fall back to the detector mask
        a = cv2.GaussianBlur(m, (0, 0), 1.5)
    return np.clip(a, 0, 1)


if __name__ == "__main__" and sys.argv[1] == "--detect":
    import glob, os, torch
    torch.set_num_threads(4)
    for f in sorted(glob.glob(sys.argv[2] + "/[0-9]*.png")):
        m = car_alpha(cv2.cvtColor(cv2.imread(f), cv2.COLOR_BGR2RGB), refine=False)
        os.makedirs(os.path.join(sys.argv[2], "masks"), exist_ok=True)
        cv2.imwrite(os.path.join(sys.argv[2], "masks", "m" + os.path.basename(f)), (m * 255).astype(np.uint8))
elif __name__ == "__main__":
    img = cv2.cvtColor(cv2.imread(sys.argv[1]), cv2.COLOR_BGR2RGB)
    a = car_alpha(img)
    cv2.imwrite(sys.argv[2], np.dstack([img[..., ::-1], (a * 255).astype(np.uint8)]))
