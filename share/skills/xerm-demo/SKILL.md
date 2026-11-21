---
name: xerm-demo
description: Record a real demo of something you built and turn it into a short, polished, shareable video, using xerm's capture tools (screenshot and screen recording) and Hyperframes for the edit. Use when the user says "/xerm-demo", "record a demo", "demo this", "brag about this", "make a launch clip of what we built", or wants footage of the app working. Unlike /brag, which builds a video from the code alone, this one films the real thing running.
---

# /xerm-demo

You built it. Now film it working.

`/brag` makes a launch video from the code. `/xerm-demo` makes one from **real footage**: you drive the running app while xerm records the screen, then cut and dress the footage into a short video. Use `/brag` when nothing runs yet; use this when it does.

## What you need

- The **xerm MCP tools** (`capture_screenshot`, `capture_record_start`, `capture_record_stop`, `capture_list`, and the `browser_*` tools). The first capture asks the user once whether you may capture their screen. If the answer is no, stop and say so; never try another way to record.
- `ffmpeg` (used to trim and assemble) and the Hyperframes skills (`hyperframes-core`, `hyperframes-animation`, `hyperframes-cli`) for titles and motion.
- The app running somewhere you can open: a local dev server, a deployed URL, or xerm itself.

## Rules that keep the user safe

1. **Say what will be recorded before you start**: the target (`xerm` window or the whole `screen`), the length, and whether voice is on. Wait for a yes unless the user already gave one.
2. **Default to the `xerm` window**, not the whole screen. Choose `screen` only when the demo needs another window, and say so first.
3. **Voice is off** unless the user asks for narration. Never turn the microphone on yourself.
4. **Nothing private on screen**: no email, tokens, `.env` files, passwords, other clients' data. Demo with sample or seed data. If you see something private in a frame, discard the take.
5. **Recordings stop themselves** (`max_seconds`, at most 300). Always call `capture_record_stop` yourself, and again check the file exists.
6. Keep every output under `demo-output/<timestamp>/` in the project, and leave the user's original captures in `~/Pictures/xerm-captures/` untouched.

## Steps

### 1. Understand what to show

Read the README, the entry points and recent commits. Answer in two lines each: what is this, who is it for, what is the one thing that makes someone say "oh nice". The demo shows **one** thing well; a tour shows nothing.

### 2. Plan the shots

Write `demo-output/<timestamp>/plan.md`: a numbered list of **shots**, each with: what the screen shows, what you will do (the exact `browser_*` actions), how long it takes (3 to 8 seconds), and the text on screen. 15 to 40 seconds in total. Shot 1 must be the result, not the setup. Include a fallback for each shot that depends on data.

Put the plan in front of the user if the demo is longer than 30 seconds, or the target is `screen`.

### 3. Rehearse without recording

Run the actions once with the browser tools and no recording. Fix anything slow, flaky or ugly (empty states, loading spinners, console errors). Use `browser_console` and `browser_snapshot` to check the page is clean. Take one `capture_screenshot` of the result: it is the poster frame and proof the demo works.

### 4. Film it

1. `capture_record_start` with the target, `max_seconds` a little over the planned length, and no voice unless asked.
2. Do the planned actions with the `browser_*` tools, with short `browser_wait` pauses so the viewer can read what appears. Move deliberately: one action, a beat, the next.
3. `capture_record_stop`. Copy the returned file into `demo-output/<timestamp>/raw.mp4`.
4. If the take is bad, say what went wrong and do another; do not ship a bad take. Three takes at most, then ask the user.

### 5. Edit

Probe the footage (`ffprobe`). Then, in order:

1. **Trim** dead air at the start and end, and cut any shot that drags (`ffmpeg -ss … -to … -c copy` for clean cuts, re-encode only when you must).
2. **Speed up** waiting (spinners, builds) to 4x so the video keeps its pace; never speed up the moment the result appears.
3. **Dress it with Hyperframes**: a title card, one caption per shot (short, concrete, no hype words), a zoom on what matters, and an end card with the project name. Follow the Hyperframes skills for structure, timing, and `npx hyperframes check`. The raw footage is a video layer inside the composition, not a screenshot of it.
4. **Audio**: if the user did not ask for voice, add quiet music only if they want it (`--music`); never mix over recorded speech. If they asked for narration, keep the recorded voice clear and duck the music under it.

### 6. Deliver

Write to `demo-output/<timestamp>/`:

- `demo.mp4` (H.264, yuv420p, faststart so it plays on phones), and `demo.gif` (at most 12 seconds, 720px wide) if asked.
- `poster.png`, the best single frame.
- `share-copy.txt`: a one-line hook, a two-line description, and what to try. Plain words, no emoji walls, no claims the demo did not show.
- `plan.md` (kept for the next run).

Tell the user the paths, the length, what was recorded (target, voice yes/no), and anything you cut. Offer the next step: vertical or square cut, a longer walkthrough, or a captioned version.

## Flags (in plain words is fine)

`--screen` whole screen instead of the xerm window · `--voice` record the user's microphone (ask first) · `--music` add a quiet track · `--vertical` or `--square` crop for phones and feeds · `--duration N` target length · `--no-title` footage only.

## Do not

- Do not record without the user knowing; do not hide the recording button.
- Do not fake results. If the feature fails on camera, fix it or say it failed.
- Do not upload or post anything. The user shares the file.
