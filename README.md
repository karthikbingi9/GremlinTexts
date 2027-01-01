# GremlinTexts

Automatically choose one original topic and produce one private, vertical
iMessage comedy Short with two fictional speakers, at least three original
photo reveals and a moving 3D voxel course. No topic input is required.

## Start in chat

Open this repository in an agent that reads AGENTS.md and has private image
generation, natural multi-speaker dialogue generation, media playback, file
delivery and shell tools. Send **Start GremlinTexts**. The agent chooses a
fresh topic and begins production without asking you for an idea.

The [production workflow](.agents/skills/gremlin-texts/SKILL.md) directs the
agent through the [original brief](.agents/skills/gremlin-texts/One-iMessage-Short-Prompt.txt).
It writes and auditions the story, generates the photos and performances,
checks the edit and delivers the MP4 with measurements, three titles and a
description with five hashtags. The renderer works locally. **Creative tools
are provided by the host agent.** A plain Python install cannot invent a story,
take a realistic photo, act both roles or perform a listening review. The
workflow must report unavailable steps and never fall back to robotic speech.

## Run from a terminal

Use Python 3.11+, FFmpeg and ffprobe with libx264 and AAC, g++ with C++17,
fontconfig, Inter Regular and Noto Color Emoji. For example, on recent Debian
or Ubuntu installations with these packages available, run

```sh
sudo apt install python3-venv ffmpeg g++ fontconfig fonts-inter fonts-noto-color-emoji
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m gremlin
```

The command starts automatically and uses the installed, signed-in
Codex CLI in workspace-write mode. Use an agent profile with the required
media tools already enabled. The CLI prints the private file path and report
when ready. The production agent examines prior topics and reserves one new
premise before writing or rendering. If the local CLI lacks those tools, use the chat workflow above
with a capable host. Use INTER_FONT and EMOJI_FONT to point at explicit
font files if fontconfig does not find the correct faces.

All production material is stored under `.private/<random-id>/` and ignored
by Git. Keep this directory private. It contains the original idea, production
logs, takes, review records and final video. There is no social, messaging or
publishing integration. The CLI uses your configured Codex session, so the
creative workflow needs the same privacy permissions as that session.
The Python renderer and tests require no network or API keys.

## Private job format

This section is for the producing agent and developers. The viewer does not
supply an idea. Run all commands at the project root. Use the returned private path
in place of JOB.

| Command | Result |
| --- | --- |
| `python -m gremlin history` | List privately recorded prior premises for the production agent |
| `python -m gremlin new` | Reserve the agent-selected premise from stdin, allocate a fresh job and seed |
| `python -m gremlin choose JOB` | Reserve the agent-selected premise in a preallocated CLI job |
| `python -m gremlin hook JOB/a` | Make a private 360 × 640, three-second audition from a two-line take |
| `python -m gremlin plan JOB` | Inspect timing.json, counts, photo groups, pacing notes and waveform.png |
| `python -m gremlin render JOB` | Render Short.mp4, decode and inspect it, write qa.json and review-template.json |
| `python -m gremlin report JOB` | Verify the MP4 digest and print status, measurements and copy |

Use the same private workspace across runs to retain topic history. Existing
`.private/*/idea.txt` records and optional `.private/prior-topics.txt` (one
premise per line) are checked for identical and close textual matches. The
agent additionally checks semantic duplicates against available scripts and
titles. A new workspace without historical records cannot guarantee that an
older video is not repeated. Prior topic records stay ignored by Git.

Keep the generated seed file. Add a fictional avatar.png (at least 86 px),
scene.wav (the full continuously acted exchange, no music or cues), original
photos at least 558 px on both axes and a UTF-8 scene.json. The following
illustrates the **two-line audition** format. The numbers identify the left
contact (0) and the right phone owner (1).

```json
{
  "cast": ["Willa", "Milo"],
  "relationship": "roommates",
  "biome": "emerald canyon",
  "lines": [[0, "You rented out my bathtub?"], [1, "Just the deep end."]],
  "photos": [
    {"file": "bath.png", "before": 0, "side": 0, "why": "Willa found a tiny diving board in her bathroom."}
  ]
}
```

For the full scene, expand the lines to the final exchange, add the second and
third photos and supply a `copy` array of four strings in this order.

1. Primary title
2. Alternate title 1
3. Alternate title 2
4. One description sentence ending in punctuation, then exactly five distinct hashtags

Use one biome from emerald canyon, cherry blossom, frost peaks, lava ruins,
golden mesa or sky islands. The renderer builds a new course from the job seed.
Photo `before` is a zero-based line index. The first appears at frame zero.
Subsequent photos appear with the indexed reaction by default. Set an optional
`at` in seconds to put one between the preceding line onset and the reaction.
The next two photos must fall in 15–30 s and 30–45 s. Use unique filenames
and shots. The agent checks who took and sent each photo and how the next
message changes the plan.

## Timing, repair and release

The aligner analyzes 10 ms energy blocks and uses dynamic programming to select
speech boundaries. Inspect the inferred starts against the words and waveform.
If necessary put the corrected `starts` array in scene.json, one time in
seconds per text, starting at zero. A photograph does not consume a voice cue.
The last spoken sound gets a one-second hold. The renderer rejects a total
outside 45–65 s. Target 48–62 s.

Each panel is laid out before animation. The renderer preserves 42 px text
and 558 px photos, splits overflowing groups, and rejects impossible layouts.
The native renderer sends 1080 × 1920 RGB frames to FFmpeg at 30 fps. Audio
uses a 48 kHz mono mix, 160 kbps target AAC and iterative decoded measurement
against −15.0 LUFS and a −1.5 dBTP ceiling.

QA checks every presentation timestamp, full video and audio decode, panel
references, black frames, gameplay motion, clipping, drift and cue offsets.
The sync report compares frame times with aligned speech and cross-correlates
the original take and cue sounds against decoded audio. It depends on accurate
line onsets. It cannot validate the spoken words, emotional delivery or joke.

After actual review, copy review-template.json to review.json. Preserve the
SHA-256 value. For each completed check record a boolean `passed` and concrete
`evidence`. For incomplete checks leave `passed` false and fill in `issue`.
Any failed automated check, missing observation or stale review yields REVIEW.
A changed video requires fresh QA. Fix defects and repeat the affected checks
before handing off the single finished file.

## Tests

```sh
python -m unittest -v
FULL_RENDER=1 python -m unittest -v
```

The full suite builds a temporary audition and a full-resolution 53-second
calibration export using geometric markers and non-speech noise. It runs
without a model or production assets. Test fixtures stay in temporary folders
and are never a production fallback.
