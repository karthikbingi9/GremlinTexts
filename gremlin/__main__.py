"""Run a single local production operation or prepare a private job for Antigravity."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

from . import QUESTION
from .production import PRIVATE, ROOT, new_job, render, timeline
from .qa import delivery


def start():
    print(QUESTION, flush=True)
    idea = input().strip()
    if not idea:
        return
    job = new_job(idea)
    rel = job.relative_to(ROOT)
    print(rel)
    print(
        "REVIEW — Private job initialized for Antigravity. "
        f"Run production directly in Antigravity with {rel}/idea.txt and "
        ".agents/skills/gremlin-texts/SKILL.md."
    )


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=["new","plan","hook","render","report"])
    parser.add_argument("job", nargs="?", type=Path)
    args = parser.parse_args()
    if not args.command:
        return start()
    if args.command=="new":
        print(new_job(sys.stdin.read()).relative_to(ROOT))
        return
    if not args.job or not args.job.is_dir() or not args.job.resolve().is_relative_to(PRIVATE):
        parser.error("Use an existing .private job directory")
    if args.command=="report":
        print(delivery(args.job))
    elif args.command=="plan":
        timeline(args.job)
        print((args.job/"timing.json").read_text())
    else:
        print(render(args.job, hook=args.command=="hook"))


if __name__=="__main__":
    try:
        main()
    except EOFError:
        pass
    except subprocess.CalledProcessError as exc:
        sys.exit(f"REVIEW — {exc} {exc.stderr or ''}")
    except (ValueError, RuntimeError, OSError, KeyError, TypeError) as exc:
        sys.exit(f"REVIEW — {exc}")
