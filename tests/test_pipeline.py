import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np
from PIL import Image, ImageDraw

from gremlin import QUESTION, RATE
from gremlin.audio import boundaries, pop, lag_ms
from gremlin.panel import layout, wrap, measure
from gremlin.production import render, validate, save
from gremlin.qa import delivery, digest, probe, REVIEWS


def calibration(folder):
    """Local test signals, never used or made available as production media."""
    starts = [0, 1.3] + [3.0+1.65*i for i in range(30)]
    samples = np.zeros(int((starts[-1]+1.45)*RATE))
    rng = np.random.default_rng(10)
    for j, (start, stop) in enumerate(zip(starts,starts[1:]+[len(samples)/RATE])):
        a, b = round(start*RATE), round((stop-.15)*RATE)
        t = np.arange(b-a)/RATE
        signal = rng.standard_normal(len(t))
        samples[a:b] = np.convolve(signal,np.ones(31)/31,mode="same")*(.4+.17*np.sin(17*t+j))
    with wave.open(str(folder/"scene.wav"), "wb") as output:
        output.setparams((1,2,RATE,0,"NONE","NONE"))
        output.writeframes((samples*32767).astype("<i2").tobytes())
    for j,name in enumerate(["avatar.png","one.png","two.png","three.png"]):
        im = Image.new("RGB",(640,640),["green","purple","orange","teal"][j])
        pen = ImageDraw.Draw(im)
        pen.ellipse((80,90,450,460), fill="white")
        pen.rectangle((170,180,310,320),fill="#152353")
        im.save(folder/name)
    scene = dict(cast=["Left","Right"],relationship="calibration", biome="sky islands",
                 lines=[[j%2, f"Test signal {j} for alignment."] for j in range(32)],
                 photos=[dict(file=f+".png",side=k%2,before=k,why="test")
                         for k,f in zip([0,11,21],["one","two","three"])],
                 copy=["Calibration","Timing","Signal","Testing only. #one #two #three #four #five"])
    (folder/"seed").write_text("1776")
    save(folder/"scene.json",scene)
    return scene, samples, starts


class Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.job = Path(folder.name)
        self.scene, self.samples, self.starts = calibration(self.job)

    def test_question(self):
        proc = subprocess.run([sys.executable,"-m","gremlin"],input="",text=True,
                              capture_output=True,check=True)
        self.assertEqual(proc.stdout,QUESTION+"\n")
        self.assertEqual(proc.stderr,"")

    def test_idea_dispatch(self):
        from gremlin.__main__ import start
        from gremlin.production import ROOT
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp, \
             patch("gremlin.production.PRIVATE",Path(tmp)), \
             patch("builtins.input",return_value="surprise me"), \
             patch("builtins.print") as output, \
             patch("shutil.which",return_value="/mock/codex"), \
             patch("subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([],0,stdout="Voice tool unavailable")
            start()
            self.assertEqual(output.call_args_list[0].args,(QUESTION,))
            self.assertEqual(next(Path(tmp).glob("*/idea.txt")).read_text(),"surprise me")
            run.assert_called_once()
            self.assertIn("idea.txt",run.call_args.kwargs["input"])
            self.assertIn("REVIEW",output.call_args_list[1].args[0])

    def test_dp(self):
        times, end, _ = boundaries(self.samples, self.scene["lines"])
        np.testing.assert_allclose(times,self.starts,atol=.031)
        self.assertAlmostEqual(end,self.starts[-1]+1.3,places=1)
        with self.assertRaises(ValueError):
            boundaries(self.samples*0, self.scene["lines"])

    def test_sync(self):
        fx = pop("send")
        self.assertAlmostEqual(lag_ms(np.pad(fx,(1440,4900)),fx,480),20)
        self.assertAlmostEqual(lag_ms(np.pad(fx,(1440,4900)),fx,3840),-50)

    def test_layout(self):
        self.scene["lines"][1][1] = "That box? 👩🏽‍💻"
        groups = layout(self.job,self.scene,self.starts,1600)
        self.assertEqual(groups[0].top,222)
        self.assertTrue(groups[0].banner)
        for j, g in enumerate(groups):
            if j:
                self.assertIsNone(g.banner)
                self.assertEqual(g.top,338 if g.items[0].image else 454)
            self.assertLess(g.top+g.render(1600).height,1400)
            self.assertLessEqual(sum(i.image is not None for i in g.items),1)
            for i,item in enumerate(g.items):
                self.assertTrue(all(measure(s,42)<=555 for s in item.rows))
                self.assertEqual(item.tail,i==len(g.items)-1 or g.items[i+1].side!=item.side)
        with self.assertRaises(ValueError):
            wrap("W"*50)

    def test_bad_evidence(self):
        self.scene["photos"][1]["before"]=3
        with self.assertRaisesRegex(ValueError,"outside"):
            layout(self.job,self.scene,self.starts,1600)
        self.scene["photos"][1].update(before=11,file="one.png")
        with self.assertRaisesRegex(ValueError,"Repeated"):
            layout(self.job,self.scene,self.starts,1600)
        self.scene["photos"].pop()
        with self.assertRaises(ValueError):
            validate(self.job,self.scene)

    def test_review_binding(self):
        final = self.job/"Short.mp4"
        final.write_bytes(b"qa unit test")
        report = dict(sha256=digest(final),duration=52,lufs=-15,true_peak=-2,worst_ms=5,
                      misses=[],issues=[],copy=self.scene["copy"])
        save(self.job/"qa.json",report)
        self.assertTrue(delivery(self.job).startswith("REVIEW"))
        notes = {k:dict(passed=True,evidence="unit test") for k in REVIEWS}
        save(self.job/"review.json",dict(sha256="old",**notes))
        self.assertTrue(delivery(self.job).startswith("REVIEW"))
        save(self.job/"review.json",dict(sha256=digest(final),**notes))
        self.assertTrue(delivery(self.job).startswith("APPROVED"))
        report["issues"].append("miss")
        save(self.job/"qa.json",report)
        self.assertTrue(delivery(self.job).startswith("REVIEW"))
        final.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            delivery(self.job)

    @unittest.skipUnless(os.getenv("FULL_RENDER"), "set FULL_RENDER=1 to run native export")
    def test_audition(self):
        self.scene["lines"] = self.scene["lines"][:2]
        self.scene["photos"] = self.scene["photos"][:1]
        save(self.job/"scene.json",self.scene)
        with wave.open(str(self.job/"scene.wav"), "wb") as output:
            output.setparams((1,2,RATE,0,"NONE","NONE"))
            output.writeframes((self.samples[:3*RATE]*32767).astype("<i2").tobytes())
        movie = render(self.job,hook=True)
        info = probe(movie,"-show_streams")["streams"][0]
        self.assertEqual((info["width"],info["height"],int(info["nb_frames"])),(360,640,90))
        self.assertFalse((self.job/"Short.mp4").exists())

    @unittest.skipUnless(os.getenv("FULL_RENDER"), "set FULL_RENDER=1 to run native export")
    def test_export(self):
        self.assertTrue(render(self.job).startswith("REVIEW"))
        report = json.loads((self.job/"qa.json").read_text())
        print({k:v for k,v in report.items() if k!="cues"})
        self.assertEqual(report["issues"],[])
        self.assertEqual(len(report["cues"]),35)
