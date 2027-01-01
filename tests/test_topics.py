"""Check unattended dispatch and duplicate topic reservation without a media model."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from gremlin.__main__ import main, start
from gremlin.production import ROOT, choose_topic, new_job, pending_job, prior_topics


class TopicTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.private = Path(temp.name)
        for target in ("gremlin.production.PRIVATE", "gremlin.__main__.PRIVATE"):
            p = patch(target, self.private)
            p.start()
            self.addCleanup(p.stop)

    def test_dispatch_without_input(self):
        def fake_agent(*args, **kwargs):
            self.assertIn("--ephemeral", args[0])
            self.assertIn("Automatically select one original topic", kwargs["input"])
            self.assertIn("gremlin choose JOB", kwargs["input"])
            self.assertIn("Never ask for an idea", kwargs["input"])
            job, = list(self.private.glob("*/seed"))
            job = job.parent
            self.assertFalse((job/"idea.txt").exists())
            choose_topic(job, "A neighbor sells tickets to a fake concert")
            return subprocess.CompletedProcess([], 0, stdout="Voice tool unavailable")
        with patch("builtins.input", side_effect=AssertionError("Must not ask for input")), \
             patch("shutil.which", return_value="/mock/codex"), \
             patch("subprocess.run", side_effect=fake_agent) as run, \
             patch("sys.stdout", new_callable=io.StringIO) as out:
            start()
            self.assertIn("REVIEW", out.getvalue())
            self.assertNotIn("What’s your idea", out.getvalue())
        run.assert_called_once()
        self.assertEqual(prior_topics(), ["A neighbor sells tickets to a fake concert"])

    def test_reject_exact_and_close_repeats(self):
        first = new_job("My roommate rented out my sofa to strangers.")
        self.assertTrue((first/"seed").exists())
        for repeat in ("MY roommate rented out my sofa to strangers!",
                       "My roommate rented out my sofa to a stranger."):
            with self.subTest(repeat=repeat):
                with self.assertRaisesRegex(ValueError, "duplicate"):
                    new_job(repeat)
        other = new_job("A dad orders dinner from the school cafeteria")
        self.assertNotEqual(first, other)
        self.assertEqual(len(prior_topics()), 2)

    def test_concurrent_runs_cannot_reserve_same_premise(self):
        def attempt(_):
            try:
                new_job("A landlord mistakes a package for his own birthday gift")
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(attempt, range(8))), 1)
        self.assertEqual(len(prior_topics()), 1)

    def test_pending_job_reservation_and_resume(self):
        job = pending_job()
        seed = (job/"seed").read_text()
        self.assertEqual(prior_topics(), [])
        premise = "My dog got invited to a wedding"
        self.assertEqual(choose_topic(job, premise), job)
        self.assertEqual(choose_topic(job, premise), job)
        self.assertEqual((job/"seed").read_text(), seed)
        with self.assertRaisesRegex(ValueError, "already"):
            choose_topic(job, "A different premise")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            choose_topic(pending_job(), premise)

    def test_imported_history_and_cli(self):
        (self.private/"prior-topics.txt").write_text("A delivery driver brings the wrong birthday cake\n")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            new_job("A delivery driver brings the wrong birthday cake!")
        job = pending_job()
        with patch.object(sys, "argv", ["gremlin","choose",str(job)]), \
             patch("sys.stdin", io.StringIO("A lost wallet belongs to a teacher")), \
             patch("sys.stdout", new_callable=io.StringIO) as out:
            main()
            self.assertEqual(out.getvalue().strip(), str(job.relative_to(ROOT)))
        with patch.object(sys, "argv", ["gremlin","history"]), \
             patch("sys.stdout", new_callable=io.StringIO) as out:
            main()
            self.assertCountEqual(json.loads(out.getvalue()), [
                "A delivery driver brings the wrong birthday cake",
                "A lost wallet belongs to a teacher",
            ])

    def test_invalid_topic_and_unavailable_cli(self):
        with self.assertRaisesRegex(ValueError, "Missing"):
            new_job("  !!  ")
        with patch("builtins.input", side_effect=AssertionError("Must not ask")), \
             patch("shutil.which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "CLI unavailable"):
                start()
        self.assertEqual(prior_topics(), [])


if __name__ == "__main__":
    unittest.main()
