"""Compile a private production job to a single checked MP4."""
import json
from pathlib import Path
import re
import secrets
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw

from . import BIOMES, FPS, RATE
from .audio import boundaries, decode, master, mix
from .panel import layout, panel_stream
from .qa import audit, delivery, REVIEWS

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT/".private"


def new_job(idea):
    if not idea.strip():
        raise ValueError("Missing idea")
    job = PRIVATE/secrets.token_hex(8)
    job.mkdir(parents=True, mode=0o700)
    (job/"idea.txt").write_text(idea)
    (job/"seed").write_text(str(secrets.randbits(32)))
    return job


def save(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)+"\n")


def validate(job, scene, hook=False):
    cast = scene["cast"]
    if (len(cast)!=2 or any(not isinstance(s,str) or not s.strip() for s in cast)
            or cast[0].casefold()==cast[1].casefold() or not scene["relationship"].strip()):
        raise ValueError("Specify two different fictional names and a relationship")
    if scene["biome"] not in BIOMES:
        raise ValueError("Unknown biome")
    lines = scene["lines"]
    if len(lines)<2 or lines[0][0]==lines[1][0]:
        raise ValueError("The second speaker must reply immediately")
    for side, text in lines:
        if side not in (0,1) or not text.strip() or text != " ".join(text.split()):
            raise ValueError("Expected [0 or 1, single-spaced dialogue]")
    photos = scene["photos"]
    if (len(photos)!=1 if hook else len(photos)<3):
        raise ValueError("One photo per audition or at least three per Short")
    for p in photos:
        if p["side"] not in (0,1) or not p["why"].strip() or not 0 <= p["before"] < len(lines):
            raise ValueError("Check photo speaker, timing and evidence notes")
        if Path(p["file"]).name != p["file"] or (job/p["file"]).is_symlink():
            raise ValueError("Use a local photo filename within the job")
    if hook:
        return
    copy = scene["copy"]
    if len(copy)!=4 or not all(s.strip() and "\n" not in s for s in copy):
        raise ValueError("Supply three single-line titles and one description")
    if len(set(s.strip().casefold() for s in copy[:3]))!=3:
        raise ValueError("Use distinct title angles")
    if not re.fullmatch(r"[^#\n]+[.!?](?: #\w+){5}",copy[3]) or len(set(copy[3].split()[-5:]))!=5:
        raise ValueError("End the description sentence with exactly five distinct hashtags")


def timeline(job, hook=False):
    scene = json.loads((job/"scene.json").read_text())
    validate(job, scene, hook)
    samples = decode(job/"scene.wav")
    starts, end, energy = boundaries(samples, scene["lines"], scene.get("starts"))
    count = round((end+1)*FPS)
    if not hook and not 45*FPS <= count <= 65*FPS:
        raise ValueError(f"Estimated {count/FPS:.2f}s outside 45–65s. Edit and realign.")
    if hook:
        count = 3*FPS
        if len(starts)!=2:
            raise ValueError("Audition only the first exchange")
    if starts[1] >= 3:
        raise ValueError("Get the second speaker on screen before three seconds")
    notes = []
    if (starts[2] if len(starts)>2 else end)>3.35:
        notes.append("Verify the reply lands aloud by three seconds")
    if hook and (end>3 or starts[1]>=3):
        raise ValueError("Audition reply must finish by 3s")
    groups = layout(job, scene, starts, count)
    words = sum(len(s.split()) for _,s in scene["lines"])
    if not hook:
        if not 28 <= len(starts) <= 42 or not 160 <= words <= 210:
            notes.append("Check pacing against 28–42 texts and 160–210 words")
        if not 48 <= count/FPS <= 62:
            notes.append("Outside target 48–62 seconds")
    plan = dict(words=words, texts=len(starts), seconds=count/FPS, starts=starts,
                speech_end=end, notes=notes,
                groups=[dict(y=g.top, items=[(i.index,i.kind,i.frame,i.y,i.height)
                                             for i in g.items]) for g in groups])
    save(job/"timing.json", plan)
    # A private waveform for checking DP cuts against dialogue in context.
    im = Image.new("RGB", (1210, (int(end/10)+1)*130), "#11151c")
    draw = ImageDraw.Draw(im)
    for j, e in enumerate(energy[:int(end*100)]/energy.max()):
        x, y = 4+(j%1000)*1.2, (j//1000)*130+73
        draw.line((x,y-50*e,x,y+50*e), fill="#65c1ef")
    for j,t in enumerate(starts):
        x,y = 4+(t%10)*120, int(t//10)*130
        draw.line((x,y+14,x,y+128), fill="#ffb849")
        draw.text((x,y),str(j))
    im.save(job/"waveform.png")
    return scene, samples, starts, end, count, groups


def render(job, hook=False):
    scene, samples, starts, end, count, groups = timeline(job, hook)
    seed = int((job/"seed").read_text())
    if not hook:
        (job/"qa.json").unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=job) as folder:
        tmp = Path(folder)
        subprocess.run(["g++","-std=c++17","-O3",ROOT/"gremlin/world.cpp","-o",tmp/"world"],
                       check=True)
        refs = panel_stream(groups,count,tmp/"panels")
        mix(samples,groups,count,tmp/"mix.wav")
        with subprocess.Popen([tmp/"world",str(seed),str(BIOMES.index(scene["biome"])),
                               str(count),tmp/"panels"], stdout=subprocess.PIPE) as world:
            try:
                subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-f","rawvideo",
                                "-pixel_format","rgb24","-video_size","1080x1920","-framerate","30",
                                "-i","-","-an","-c:v","libx264","-threads","6","-preset","veryfast",
                                "-crf","16","-pix_fmt","yuv420p","-fps_mode","cfr",
                                tmp/"picture.mp4"], stdin=world.stdout,check=True)
            finally:
                world.stdout.close()
            if world.wait():
                raise ValueError("Background or panel composition failed")
        if hook:
            subprocess.run(["ffmpeg","-v","error","-y","-i",tmp/"picture.mp4","-i",
                            tmp/"mix.wav","-vf","scale=360:640","-c:v","libx264","-c:a","aac",
                            job/"audition.mp4"], check=True)
            return job/"audition.mp4"
        final = tmp/"Short.mp4"
        master(tmp/"mix.wav",tmp/"picture.mp4",final)
        result = audit(final,scene,samples,starts,end,groups,refs,count)
        final.replace(job/"Short.mp4")
        save(job/"qa.json",result)
        save(job/"review-template.json",dict(sha256=result["sha256"], **{
            k: dict(passed=False,evidence="",issue="") for k in REVIEWS}))
    return delivery(job)
