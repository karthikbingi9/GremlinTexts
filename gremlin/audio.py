"""Analyze one performed scene. Never synthesize dialogue or guess a missing voice."""
import json
import math
import subprocess

import numpy as np

from . import FPS, RATE

HOP = RATE // 100


def ffmpeg(*args, data=None, log="error"):
    return subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-v", log, "-xerror",
                           "-y", *map(str, args)], input=data, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def decode(path):
    raw = ffmpeg("-i", path, "-map", "0:a:0", "-ac", 1, "-ar", RATE, "-f", "f32le", "-")
    return np.frombuffer(raw.stdout, dtype="<f4")


def meter(path):
    result = ffmpeg("-i", path, "-vn", "-af", "loudnorm=I=-15:TP=-1.5:print_format=json",
                    "-f", "null", "-", log="info").stderr.decode()
    report = json.loads(result[result.rfind("{"):result.rfind("}")+1])
    values = float(report["input_i"]), float(report["input_tp"])
    if not all(map(math.isfinite, values)):
        raise ValueError("No measurable audio")
    return values


def boundaries(samples, lines, anchors=None):
    """Find low-energy gaps with plausible durations using a global shortest path.

    Costs combine the energy before a candidate, energy after it, pause length
    and the duration expected from the actual text. Anchors are verified onsets
    in seconds from a word aligner or corrections made against the waveform.
    """
    blocks = samples[:len(samples)//HOP*HOP].reshape(-1, HOP)
    energy = np.sqrt(np.mean(blocks**2, axis=1))
    if len(energy) < 50 or not np.all(np.isfinite(energy)) or energy.max() < .0001:
        raise ValueError("Missing or silent performance")
    scale = np.percentile(energy, 95)
    voiced = np.flatnonzero(energy > max(scale*.035, .00005))
    start, end = int(voiced[0]), int(voiced[-1])+1
    if start > 3:
        raise ValueError(f"Trim {start/100:.2f}s leading silence so speech starts at frame zero")
    level = np.clip(energy/max(scale, .0001), 0, 1)
    if anchors is not None:
        if len(anchors) != len(lines) or not 0 <= anchors[0] <= 1/FPS:
            raise ValueError("Supply one verified onset per line, starting at frame zero")
        starts = np.array(anchors, dtype=float)
    else:
        # Sample the whole envelope, including short gaps inside fast exchanges.
        grid = np.arange(0, end, 2)
        sums = np.r_[0, np.cumsum(level, dtype=float)]
        before = (sums[grid]-sums[np.maximum(grid-6, 0)])/6
        after = (sums[np.minimum(grid+6, end)]-sums[grid])/6
        cost = 15*before + 4*np.maximum(0, .24-after)
        weights = np.array([.8 + len(text.split())*.6 + len(text)*.09 for _,text in lines])
        expected = weights * end/weights.sum()
        states = np.full(grid.size, np.inf)
        states[0] = 0
        parents = []
        for t in expected[:-1]:
            best = np.full_like(states, np.inf)
            parent = np.full(grid.size, -1)
            for step in range(max(8, int(t*.18)), min(grid.size, int(t*1.18)+12)):
                loss = ((2*step-t)/max(.32*t, 12))**2
                candidate = states[:-step]+loss+cost[step:]
                mask = candidate < best[step:]
                best[step:][mask] = candidate[mask]
                parent[step:][mask] = grid[step:][mask]//2-step
            states = best
            parents.append(parent)
        last = end-grid
        states += ((last-expected[-1])/max(.32*expected[-1], 12))**2
        states[last < 16] = np.inf
        if not np.isfinite(states.min()):
            raise ValueError("Cannot segment take. Check the dialogue and recording.")
        i = int(states.argmin())
        positions = []
        for parent in reversed(parents):
            pos = grid[i]
            while pos > 0 and pos > grid[i]-6 and level[pos-1] > .035:
                pos -= 1
            while pos < end and pos < grid[i]+6 and level[pos] < .035:
                pos += 1
            positions.append(pos/100)
            i = parent[i]
        starts = np.array([start/100, *reversed(positions)])
    if not np.all(np.isfinite(starts)) or np.min(np.diff(np.r_[starts, end/100])) < .14:
        raise ValueError("Invalid, overlapping or very short cue. Check line onsets.")
    for t in starts:
        i = round(t*100)
        if level[i:i+10].max() < .035:
            raise ValueError(f"Onset in silence at {t:.2f}s. Recheck the take.")
    starts[0] = 0
    return starts.tolist(), end/100, energy


def pop(kind):
    t = np.arange(int(.083*RATE))/RATE
    freq = {"send": 990, "receive": 680, "photo": 1570}[kind]
    # Soft, distinct transients with an identifying chirp for decoded sync checks.
    return (.062*np.sin(2*np.pi*freq*(t+3.1*t*t)) *
            (1-np.exp(-t*920))*np.exp(-t*48)).astype("float32")


def mix(samples, groups, count, target):
    audio = np.zeros(count*RATE//FPS, dtype="<f4")
    n = min(len(samples), len(audio))
    rms = math.sqrt(np.mean(samples[:n]**2))
    audio[:n] = samples[:n]*(.15/max(rms, 1e-6))
    for group in groups:
        for item in group.items:
            pos = item.frame*RATE//FPS
            fx = pop(item.kind)
            audio[pos:pos+len(fx)] += fx
    ffmpeg("-ar", RATE, "-ac", 1, "-f", "f32le", "-i", "-", "-c:a", "pcm_f32le",
           target, data=audio.tobytes())


def master(mix_path, video, dest):
    """Measure again after each AAC encode. Only remux video on retries."""
    loud, _ = meter(mix_path)
    gain, ceiling = -15-loud, -2.35
    for _ in range(5):
        limit = 10**(ceiling/20)
        chain = (f"volume={gain}dB,aresample=192000,alimiter=limit={limit}:"
                 "attack=4:release=60:level=false:latency=true,aresample=48000")
        ffmpeg("-i", video, "-i", mix_path, "-map", "0:v", "-map", "1:a",
               "-c:v", "copy", "-af", chain, "-ar", RATE, "-ac", 1, "-c:a", "aac",
               "-b:a", "160k", "-movflags", "+faststart", dest)
        loud, peak = meter(dest)
        if abs(loud+15) <= .05 and peak <= -1.5:
            return
        gain += -15-loud
        if peak > -1.5:
            ceiling -= peak+1.75


def lag_ms(actual, reference, offset, *, with_score=False):
    """Cross-correlate a local window against the decoded stream, with subframe precision."""
    radius = RATE//10
    left = max(0, offset-radius)
    window = actual[left:offset+len(reference)+radius]
    if len(window) < len(reference):
        raise ValueError("Truncated audio cue")
    size = 1 << (len(window)+len(reference)-1).bit_length()
    spectrum = np.fft.rfft(window, size)*np.fft.rfft(reference, size).conj()
    score = np.fft.irfft(spectrum, size)[:len(window)-len(reference)+1]
    idx = int(score.argmax())
    delay = (idx+left-offset)*1000/RATE
    if with_score:
        # Relative magnitude of the matched cue. A lag alone can match pure noise.
        return delay, float(score[idx] / max(np.dot(reference,reference), 1e-10))
    return delay


def sync_report(samples, decoded, groups, starts):
    rows = []
    for group in groups:
        for item in group.items:
            offset = item.frame*RATE//FPS
            fx = pop(item.kind)
            # Remove the original dialogue by least squares in this local window.
            # Speech can overwhelm a soft cue even after high-pass filtering.
            left, right = max(0, offset-RATE//5), min(len(decoded),offset+RATE//4)
            source = samples[left:right]
            residual = decoded[left:right].copy()
            gain = np.dot(source, residual[:len(source)]) / max(1e-9, np.dot(source,source))
            residual[:len(source)] -= gain*source
            lag, strength = lag_ms(residual, fx, offset-left, with_score=True)
            row = dict(line=item.index, kind=item.kind, frame=item.frame, pop_ms=round(lag, 3),
                       pop_strength=round(strength, 3))
            if not item.image:
                start = starts[item.index]
                pos = round(start*RATE)
                voice = samples[pos:pos+int(.32*RATE)]
                drift = lag_ms(decoded, voice, pos)
                row["bubble_ms"] = round(1000*(item.frame/FPS-start)-drift, 3)
                row["voice_drift_ms"] = round(drift, 3)
            rows.append(row)
    return rows
