"""Decode the deliverable and report observations separately from manual reviews."""
import hashlib
import json
import subprocess

import numpy as np

from . import FPS, RATE, FIELDS
from .audio import decode, meter, sync_report


REVIEWS = {
    "story": "Fresh premise, clue, payoff, prior work and spoiler-free copy",
    "openings": "Ten openings, three endings, two phone-size muted and voiced auditions",
    "photos": "Distinct realistic evidence, continuity, crops, legibility and consequences",
    "acting": "Two natural voices, alternate reads, emotional turns and natural pacing",
    "words": "Exact dialogue, first and last sounds, waveform and every line onset",
    "muted": "Full muted playback at 1x including reading time and payoff",
    "listening": "Full audio-only playback at 1x, including breaths and loud passages",
    "playback": "Full final playback at 1x, layout, motion, pops and opening rewatch",
}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def probe(path, *args):
    result = subprocess.check_output(["ffprobe", "-v", "error", "-of", "json", *args, path])
    return json.loads(result)


def inspect_frames(path, refs, count):
    # Decode every frame and check the encoded panel against the layout at that PTS.
    # Motion is measured below the maximum panel extent, independently of chat changes.
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", path, "-an",
           "-vf", "scale=270:480:flags=area,format=gray", "-fps_mode", "passthrough",
           "-f", "rawvideo", "-"]
    bad, dark, frozen = [], [], []
    prev = None
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        try:
            for index in range(count):
                data = proc.stdout.read(270*480)
                if len(data) != 270*480:
                    raise ValueError(f"Incomplete decoded video at frame {index}")
                frame = np.frombuffer(data, dtype=np.uint8).reshape(480,270).astype(np.int16)
                if frame.max() < 30 or (frame < 12).mean() > .985:
                    dark.append(index)
                if prev is not None and np.abs(frame[352:] - prev).mean() < .08:
                    frozen.append(index)
                prev = frame[352:]
                if index in refs:
                    top, pic = refs[index]
                    y = top//4
                    ref = np.asarray(pic.convert("L"), dtype=np.int16)
                patch = frame[y:y+ref.shape[0],25:245]
                if np.abs(patch-ref).mean() > 10:
                    bad.append(index)
            if proc.stdout.read(1):
                raise ValueError("More decoded frames than scheduled")
        except Exception:
            proc.kill()
            raise
        if proc.wait():
            raise ValueError("Full video decode failed")
    return dict(black=dark, frozen=frozen, panel_mismatch=bad)


def audit(path, scene, samples, starts, speech_end, groups, refs, count):
    meta = probe(path, "-show_streams", "-show_format")
    video, audio = meta["streams"]
    duration = float(meta["format"]["duration"])
    drift = 1000*(float(audio["duration"])-float(video["duration"]))
    issues = []
    if (video["codec_name"], video["pix_fmt"], video["width"], video["height"],
        video["avg_frame_rate"], video["r_frame_rate"]) != ("h264","yuv420p",1080,1920,"30/1","30/1"):
        issues.append("Video format mismatch")
    if (audio["codec_name"], audio["sample_rate"], audio["channels"]) != ("aac","48000",1):
        issues.append("Audio format mismatch")
    bitrate = int(audio.get("bit_rate", 0))
    if not 144000 <= bitrate <= 176000:
        issues.append("Measured AAC rate outside 160 kbps ±10%")
    if not 45 <= duration <= 65 or abs(drift) > 1000/FPS:
        issues.append("Duration or stream drift outside limits")
    frames = probe(path, "-select_streams", "v", "-show_frames",
                   "-show_entries", "frame=best_effort_timestamp_time")["frames"]
    pts = [float(f["best_effort_timestamp_time"]) for f in frames]
    if len(pts) != count or any(abs(t-i/FPS) > 1e-5 for i,t in enumerate(pts)):
        issues.append("Frame count or timestamp mismatch")
    start_ms = float(audio["start_time"])*1000
    if abs(start_ms) > 1000/FPS:
        issues.append("Audio start offset exceeds one frame")
    visual = inspect_frames(path, refs, count)
    for key, failed in visual.items():
        if failed:
            issues.append(f"{key} on {len(failed)} frame(s), first at {failed[0]}")
    decoded = decode(path)
    if np.max(np.abs(decoded)) >= 1 or len(decoded)/RATE < speech_end+.85:
        issues.append("Audio clipping or short tail")
    loud, peak = meter(path)
    if abs(loud+15) > .05 or peak > -1.5:
        issues.append("Decoded loudness or true peak outside limits")
    rows = sync_report(samples, decoded, groups, starts)
    if any(r["pop_strength"] < .08 for r in rows):
        issues.append("One or more decoded sound cues could not be verified")
    offsets = [(r["kind"],r["line"],key,abs(v)) for r in rows for key,v in r.items()
               if key.endswith("_ms")]
    misses = [row for row in offsets if row[-1] > 1000/FPS]
    if misses:
        issues.append(f"{len(misses)} cue offsets exceed one frame")
    return dict(sha256=digest(path), duration=duration, video_frames=len(pts),
                lufs=loud, true_peak=peak, audio_bps=bitrate, video_bps=int(video["bit_rate"]),
                stream_drift_ms=round(drift,3), decoded_frames=visual,
                photo_times=[r["frame"]/FPS for r in rows if r["kind"]=="photo"],
                worst_ms=max(o[-1] for o in offsets), misses=misses, cues=rows,
                issues=issues, copy=scene["copy"])


def delivery(job):
    result = json.loads((job/"qa.json").read_text())
    if digest(job/"Short.mp4") != result["sha256"]:
        raise ValueError("MP4 changed since QA. Rerender and recheck.")
    issues = result["issues"].copy()
    review = job/"review.json"
    data = json.loads(review.read_text()) if review.exists() else {}
    if data.get("sha256") != result["sha256"]:
        data = {}
    for key, label in REVIEWS.items():
        note = data.get(key, {})
        if note.get("passed") is not True or not str(note.get("evidence") or "").strip():
            issues.append(label + " — " + (note.get("issue") or "unverified"))
    status = "REVIEW" if issues else "APPROVED"
    stats = ("{duration:.3f} s · {lufs:.2f} LUFS · {true_peak:.2f} dBTP · "
             "worst sync {worst_ms:.2f} ms · ").format(**result)
    lines = [status, stats + f"{len(result['misses'])} misses"]
    lines.extend(f"• {issue}" for issue in issues)
    lines.extend(f"{field} — {value}" for field, value in zip(FIELDS, result["copy"], strict=True))
    return "\n".join(lines)
