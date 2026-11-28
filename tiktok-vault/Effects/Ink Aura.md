# Ink Aura (Medusa Ink style)
**What it does:** a copy of a cutout sticker sits behind it and keeps leaking ink that drifts and curls outward, like ink bleeding in water. **One color** with depth from tone (thin ink is deep, dense ink is a bit brighter), plus a soft glow.
**Good for:** subject reveals, hype moments, flexing an item (bike edits). #effect #glow #overlay

## Needs
`pip install opencv-python-headless numpy pillow "rembg[cpu]"`. rembg is only for making cutouts.

## Steps
```bash
# 1. cut out the subject (transparent png)
ffmpeg -ss 2.0 -i clip.mov -frames:v 1 src.png
python3 -c "from rembg import remove; from PIL import Image; remove(Image.open('src.png')).save('cut.png')"
# 2. aura
python3 scripts/aura.py --bg clip.mp4 --sticker cut.png --out out.mp4 --color "#ff1a1a"
```
`--sticker` can also be a video with alpha (ProRes 4444 .mov / webm) for a moving cutout.

## Knobs
| flag | does | default |
|---|---|---|
| `--color` | ink color hex. **One color** (auto tones). Comma list = custom tones dark→bright | #ff1a1a |
| `--spread` | how far the ink bleeds out | 1.0 |
| `--flow` | how much it swirls/curls | 1.0 |
| `--bleed` | fuzzy fibrous edges (0 = clean) | 1.0 |
| `--cuts` | random cuts everywhere | 0.08 |
| `--center-cuts` | extra cuts in the middle (near the subject) | 0 |
| `--layers` | **stacked colors outer→inner** `color:spread`, e.g. `"#ff1a1a:1,#8a2be2:.7,#ff7ad9:.45"` | off |
| `--glow` | glow strength | 0.6 |
| `--boil` | hold frames (2 = choppy) | 1 |
| `--bolts` | lightning, **off by default** (user doesn't want it) | 0 |
| `--start` / `--end` | when it's on (sec) | whole clip |
| `--hide-sticker` | aura only | off |

## How it works
Ink density field: each frame it's advected by a smooth noise flow plus an outward push (away from the shape) and a slight upward drift, decays, blurs, and gets re-injected from the sticker's alpha. Rendered with fibrous noise edges and posterized tones.

## History / user feedback
- v1: noise-warped blob with posterized bands + lightning. Too blobby, uniform pink rim looked like a sticker outline.
- v2: random color patches + random cuts. User: "doesn't look right."
- User's ref was 2 Medusa Ink overlays stacked, which is why it had 2 colors. **Default is ONE color.**
- v3 (current): real ink-bleed sim, red, no lightning. Avoid: dark/muddy edge tones, a bright ring hugging the subject, outlines.
- v4: user wanted **a lot more cuts in the middle**. Added `--center-cuts`, so the dense area near the subject gets heavily cut and the outer bleed stays mostly whole.

## Example: car demo
- BMW E36 photo (Aatomotion, CC BY, found via the Openverse API). Flickr direct links are blocked from this container, so use `https://api.openverse.org/v1/images/<id>/thumb/?full_size=true`.
- Steps: cutout via rembg → place on a 1080x1920 canvas with a blurred, darkened copy as the bg → aura `--start 1.5` synced to the phonk drop → flash + shake + slight zoom at the drop.
- Free car photos: Openverse `?q=drift car&license=cc0,pdm,by`.
- v5 (current): user wants it **filled fully inside** (center cuts now default 0) plus **layered tinier auras inside in different colors**. Added `--layers`. Every layer gets the same swirl, and inner layers get more ragged edges. Otherwise a small inner layer turns into a thin uniform rim (= outline, which the user hates). Inner spread ≥ .45. Default look: red .1 / purple .7 / pink .45.
- Moving clip: cut out each frame with rembg `isnet-general-use` (~1s/frame CPU), then `--sticker "dir/%04d.png"`. Pick shots with ONE isolated car, or the cutout grabs background cars too.
- Per-layer speed: `--layers "#ffffff:1:1,#000000:.6:1.8"` = the user's white outer + faster, tinier black inner aura (Pagani example, Nov 2026)
- **Speed**: user hates waiting. bria per frame (~10s/frame) is too slow for whole clips. For aura clips use Mask R-CNN masks + isnet refine (~1s/frame). Save bria for single transition frames

## v6 = INK BLEED (`scripts/inkbleed.py`), the real copy of the user's bike edit
- User: the aura.py versions "look like fire". The ref (CapCut Medusa Ink) is **flat solid ink patches** (purple fill) that bleed along the subject's **outline AND its own body lines** (mostly ON the subject, a little outside), each patch with a **thin light inner edge + thin red outer edge**. No glow, no gradient, no smoke. Small jagged edges, gaps between patches so the subject still shows, boils every 2 frames, grows in fast
- The user's 2-color look was 2 stacked overlays (purple layer, then an orange/yellow one): `--layers "fill/inner/outer:size:speed,..."`
- Good settings on a 1080p car: `--reach 9 --inside 8 --cover 0.5 --edge 2.2` (default single purple layer)

## v7 = MEDUSA INK (`scripts/medusa.py`), the EXACT copy (user approved direction after rejecting inkbleed.py)
Studied at pixel level against the user's bike edit (tested on the same bike frame side by side):
- Ink is **BEHIND** the subject (cutout stays on top), in a band hugging the edges, incl. holes (inside wheels, between tubes)
- Field = distance outward from the silhouette, noise-warped, with variable reach (0 = gaps)
- **Hard colour bands**: white veins → lavender halo → blue-purple fill (98,62,232) → thin magenta → red/orange rim. NO glow/gradient
- **White veins = warped contour lines running parallel to the edges** (lightning look) + a few noise ridges
- Re-boils every frame, grows in ~2 frames. Presets: purple (default), orange (user's 2nd layer). `--reach` 1.35 for cars (solid shapes need more spread than a thin bike)
- REJECTED looks: soft smoke/glow (aura.py = "looks like fire"), flat blobs ON the subject with outline only (inkbleed.py = "not an ink bleed")

## THE user's ink = their Koenigsegg car edit (first TikTok link, 13.2s / 14.5s / 15.3s), `medusa.py --mono --reach 2.0`
- When the user says "my ink bleed / aura", they mean **the B&W one from their Koenigsegg edit**, NOT the purple bike one
- Look: **black ink blobs broken up tight against the car** + a **thick white/grey CLOUDY ink band** outside it (cauliflower / smoke-cloud edges with fine detail, grey shading inside the white, black specks). Uneven thickness, behind the car. In the edit it pops in as a transition (slide-in blur → boil → smear out = `auratr` timing)
- Compare against `tt/1.mp4` frame 14.5 (black Jesko over white car) side by side before sending
- v2 feedback: "way too bulky, not bleed, moves too fast". Now: `--mono --reach 1.0 --speed 0.35 --grow 0.7`, reach = clip((b-.38)*3.4, 0, 2.6) (gaps + long fingers), ease-out creep from the edge. Avoid a uniform ring (= outline)
