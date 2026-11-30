# Car Edit Style (user's H7 edits)
Ref: user's own edit, "high quality greyscale koenigsegg edit", Mountain King Funk, account H7editz.

- **Greyscale** grade (contrast up) on all footage. Aura stays colored so it pops
- ~~Intro = review clip~~ → user changed this: **NO people in any clip** (no reviewers, hands, drivers or pedestrians clearly visible) and **NO captions/burned-in text**
- **Footage = raw supercars driving on the road** (spotting style, like the example edits). Best raw source: TikTok **@hypercarsoflondon** (raw London/Monaco spotting). Only use clips TikTok serves in **1080p**: check with `yt-dlp -S res,br --print '%(height)s'`, since many are only 540/720p
- **Quality matters a lot**: decode with lanczos + light hqdn3d + unsharp, render aura intermediates at crf 6–11, final x264 crf 12 slow tune film, 320k audio. Don't double-encode at low quality, and don't blur frames except for intended whips
- **Aggressive + clean** = fast beat cuts, but **NO screen shake, NO zoom-in/zoom punches** (full frame, framed like the reference edits). Flash on the drop only
- **Aura is per-video**: the user said forget it for the hypercars edit. Ask/decide per edit, not by default
- **Format: RAW full frame.** NO cropping or zooming of clips. A landscape crop out of vertical clips = zoomed in and rejected ("they aren't raw", bad tracking). Vertical clips → vertical 1080x1920 output. Only make landscape if the source footage is landscape
- **Clip change every OTHER beat** after the drop. On the in-between beat comes the user's **"flash transition"** = the preview: the next clip's car is cut out, pops in **pure white** over the current shot, fades back to its real tone over 1 beat, then the clip cuts in (`preview` flag on every post-drop shot, `t_preview` = 1 beat). NOT a full-screen white flash
- **Source quality ceiling**: TikTok clips are compressed; YouTube downloads are bot-blocked here; Pexels/Pixabay 403; Mixkit/Coverr only have generic or CGI cars. Real 4K raw = the user has to send clips themselves
- **RAW = no upscaling.** TikTok "1080p" spotting clips are often upscaled 720p (soft). Measure with `scripts/detail.py` (bounce through half-res: higher = more real detail). Native 720p clips scored 7–10.7 vs ~6 for the "1080p" ones. Use the sharpest native clips and **output at the source res** (720x1280 = same as the user's 1280x720 example). Never scale up
- **Beat sync**: never trust librosa's tempo alone. Fit the grid with least squares on the strong onsets after the drop (tempo + phase), then check the residuals (±8ms) and verify the rendered cuts/flashes against the grid. User sound (Brant•editzzzz™ "Original Sound") = drop 4.4047s, 170.165 BPM, loops at ~11.3s
- **Max quality**: x264 crf 10 preset slower, high profile, tune film, 320k AAC, no scaling
- **Intro jump cuts**: on every beat in the intro the same clip skips ahead 0.8s (`jump` flag, `jump_skip` 0.8, `beat0` = song beat phase) and plays normally between beats
- **User HATES the ink/aura transition**. Don't use it. Straight beat cuts + the preview transitions (their last 2) only
- **Rev clip**: one shot should be a car revving, **rev WAY louder than the song** (boost the rev to ~-8 dB RMS, duck the song to ~0.38 under it). Pick a sustained pull, not short blips: hypercarsoflondon f12.mp4 9.7–12.4s = V12 pull, with its audio carrying on under the next beat cuts (`rev` flag in car_edit2: ~2.3s of the clip's audio, highpassed, faded). Find revs by RMS spikes + broadband harmonic blips in the spectrogram (hypercarsoflondon huracan.mp4 ~14.5s = double blip)
- **H7 logo** (`Assets/` → user's logo png, chrome H7 with santa hat on black): fades and zooms in over the intro shot, holds, fades out right as the drop hits
- **Drop:** hard cut on the drop with a flash, then cuts every 2 beats, zoom punch + shake + motion blur on every cut, flash on each bar downbeat
- Aura hero shots on the first bar of the drop and the last bar
- User adds extra effects themselves afterwards

## Transitions copied from the user's edit (`car_edit2.py`)
- **ink** (aura transition): the next shot's car is revealed through a growing ragged ink mask (distance from the car's cutout + noise), with a white torn fringe on the mask edge, then a radial zoom-blur whip lands on the beat
- **preview** (the user's last 2 transitions): the next shot's subject is cut out and fades in over the current shot as a glowing white silhouette, settles to real tone, then hard cut. The edit ends with a fade to black
- **Cutouts must be ONLY the car**: `scripts/car_cut.py` = Mask R-CNN (COCO car) picks the main car, then bria-rmbg refines the edges inside that region. Each model runs in its own process (bria peaks ~8.5–9.3GB, OOM if combined); ORT arena disabled in cutout_seq.
- Old cutouts: `scripts/cutout_seq.py` keeps the biggest blob only. `bria-rmbg` is much more accurate than isnet but ~10s/frame on CPU. Pick aura shots with ONE car and nothing in the foreground

## Pipeline (`scripts/car_edit.py` + json config)
0. User sends the song as a screen recording of the TikTok sound page: pull the audio, find where it loops (TikTok previews loop) and where the drop is (low-band energy jump)
1. `yt-dlp` TikTok videos work (`https://www.tiktok.com/@user/video/<id>`, list a profile with `--flat-playlist`). **YouTube downloads are bot-blocked here** (search works, downloads don't)
2. Pick an intro review line + shots (contact sheets at 1fps with timestamps)
3. Aura shots: extract greyscale clip → rembg per frame → `aura.py --layers ...`
4. `car_edit.py cfg.json`: song + bpm + drop time, intro clip, logo, shots `[src, start, beats, "aura"|""]`
- Watch for burned-in text in source clips (captions, "KOENIGSEGG ASMR") and start the shot after it

## Feedback on v7 (hypercars)
- Clean, but **felt random and not cool**. Every shot needs a cool part of the car in frame (front, wheels, rear lights, exhaust, side profile up close), picked on purpose and not just "car somewhere in frame"
- **Cutouts must be perfect.** Check every cutout frame by eye and fix bad ones (refine masks, pick frames where the car is clear)
- **Only use the clips the user sends** when they send them. No random filler
- Aura transition is OK again, but **copy the user's version exactly**: 2 layered auras moving at different speeds, one a bit smaller/inside, **white + black multicolor** (like their edit), not red/purple
- Keep the H7 logo intro
- Uploads over ~30MB fail in the app: ask for a share link (Google Drive "anyone with link", Dropbox `?dl=1`) or trimmed/split clips

## User's AURA transition (studied frame by frame from their koenigsegg edit) = `auratr` flag
- 1 beat before the cut, the NEXT clip's car pops in as a cutout sticker over the current shot: **slides in fast with heavy horizontal motion blur** (~0.16 of the beat), **boils** (updates every 2 frames), then **smears out** horizontally into a hard cut on the beat
- Around the car: **inner BLACK layer** (darkened next frame, tighter, slow noise) + **outer WHITE ragged/torn layer** (wider, faster noise). 2 layers moving at different speeds
- Pagani edit (Nov 2026): user sent a Drive zip (gdown works; strip __MACOSX). Clips = YouTube 1080p downloads (filmed in 4K). Landscape → 1920x1080 output, no crop
- Close-ups that fill the frame (carbon panels, exhaust, headlights) = **hard cut, no cutout transition**. Only do preview/aura into shots where the car/wheel is a separable object, and check every cutout by eye
- Bugs fixed: the landscape crop must only run for VERTICAL sources (it loaded bria in-process → OOM). `"aura" in flags` matched "auratr" → use `.split()`. Do cutouts in a pre-pass before loading all frames
- Rev can come from another clip's audio: shot extra `{"rev_src":..., "rev_start":...}` (used the in-car V12 pull from the review at 484s under a no-people exterior shot)
- Nov 2026: user said "just stitch raw clips, no transitions or flashes": plain hard cuts every other beat, no preview/aura/flash, no sharpening (`sharp: null`). Logo, intro jump cuts and rev kept. Sent color + B&W versions
- Check each shot window for cuts inside the SOURCE clip (cinematic videos cut fast). Pick spans inside one source shot
- Cuts go on the HEAVY beats (kick). For the Brant sound, kicks after the drop are on the ODD beats (k=0,3,5,7,...), so cut there. Measure per-beat kick energy (<120Hz) and don't assume even beats
- Jump cuts must visibly move: use fast-moving rolling shots, per-shot `jump_skip` (1.1 on slower rolling shots), never let a jump run into a source shot's black fade-out (the code warns on frame run-out)
- **24fps sources → minterpolate to 30fps** (plain fps= repeats every 4th frame = stutter that looks like freezing)

## User's EXACT CapCut transition (from their timeline screenshots, Nov 2026) = `kfink` flag in car_edit2
- Overlay layer = the NEXT shot's car cutout with the ink (their original ink is yellow/white/black; it ends up B&W after the edit's filter, so use B&W `mono_ink`)
- 3 keyframes: **kf1** overlay off-screen right → graph **Cubic Out** → **kf2** right of centre (~+0.16W) and bigger (~1.15x) → graph **Cubic In** → **kf3** = exactly where the car sits in the next shot (scale 1) → hard cut to the next clip on the hard beat. The fast entry and the fast end both read as motion blur
- Used on the soft beat between every hard-beat clip change, every time a different car angle. Every post-drop shot must be a separable car angle (full car / wheel), so close-ups get dropped
- User APPROVED the B&W ink v2 (`medusa.py --mono --reach 1.0 --speed 0.35`): "yes very good"
- Intro jump cuts must stay inside one source scene. Find scene cuts with frame-diff (huayra_a scenes: 25.12–33.33 rolling, 41.29–45.33 rolling, 49.79–53.33 rolling). A jump that ran past 33.33 = the "broken clip" under the logo
- BUG lesson: flag matching must be whole-word (`flags.split()`). "kfink" contained "ink" and fired the old ink-reveal + pre-roll offset (black blob + wrong scene)

## Beat-sync lesson (Brant sound): the DROP is the 808 hit at **4.328s**, ~75ms BEFORE the clap grid (4.405)
- Clap/snare onsets = the steady 170.17 BPM grid. The 808 kicks are syncopated (funk). For the drop cut, snap to the 808 attack (frame 4.333); keep the other hard-beat cuts on the clap grid
- Detect kick attacks with a causal <100Hz envelope (+10dB rise in 30ms). Full-band onset detection lags the 808
- First kfink transition then runs from the pre-drop clap (4.052) to the drop: per-shot `tkf`

## Transition target shots = car FARTHER away (aura visible): `scripts/find_far_cars.py clip.mp4 0.5`
- Keep shots where the car bbox is 4–35% of the frame with ≥3% margin on all sides; check each window stays inside one source scene (frame-diff)
- Pagani picks: carbon 1.0 / 7.25 / 23.0 / 61.5 / 66.5 / 75.7, huayra_a 1.0 / 20.0 / 56.0
- kfink v2: each transition enters from a different angle (right, left, bottom, top-right, top-left, top, bottom-left, bottom-right), overshoots past its spot to the opposite side (Cubic Out), then settles back onto the next clip's car (Cubic In)
- Hard-beat spacing: the first hard cut must match the others (user: same spacing as the rest), so first = second - 2 beats
- Rev voice leak: the review's in-car rev at 484s had the reviewer talking. Fix = demucs `--two-stems=vocals` on the rev window and use no_vocals.wav (clean span 484.5–487). Always strip vocals from rev audio taken from review videos

## Regera hard edit (Nov 2026): `scripts/hit_edit.py`
- Song: "Deep End (Hardtekk)" TikTok sound (~20s, ~131 BPM with fills and speed changes). Cut on EVERY detected kick (<120Hz attack detector) even where the spacing changes
- Transition style changes by section: small jump cuts (0–4.9) → hold through the breakdown → B&W ink "aura pops" on every hit (6.87–12.74) → white flashes on every hit (12.74–end)
- Clips: regA = cinematic Regera film (1920x960, 23.976fps, so minterpolate). Car-only windows via `scripts/scan_car_shots.py` (car detected, no person). Avoid the logo overlay (~27–31s) and the end credits (665s+). regB = 720p review, unused
- Output 1920x960 native (no zoom/upscale)
- REJECTED (Regera v1, "sooo bad"): hit_edit.py's low-band kick detector was ~30ms late, and its ink "pops" and flashes didn't match the approved transitions. RULES: (1) beat grid = least-squares fit on full-band onsets (Deep End = 131.249 BPM, beat0 0.3762, ±10ms); (2) "aura transition" ALWAYS = car_edit2 `kfink` (keyframe fly-in + B&W ink); (3) "flash transition" ALWAYS = `preview` (white cut-out that fades to tone); (4) build hard edits with car_edit2.py, not new one-off scripts
- Regera v2 feedback: "zooming in, not on beat". Clips weren't scaled (verified). The zoom feel = kfink overlay at 1.15x (now `kf_scale: 1.0`). Off-beat feel = transitions starting at HALF beats (cut every beat + half-beat transition). FIX: every visual event lands ON a beat: clip change every 2 beats, transition fills the whole in-between beat (Pagani layout)
