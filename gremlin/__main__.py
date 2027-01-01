"""Run the creative agent or a single local production operation."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from .production import (PRIVATE, ROOT, choose_topic, new_job, pending_job,
                         prior_topics, render, timeline)
from .qa import delivery


def start():
    job = pending_job()
    if not shutil.which("codex"):
        raise RuntimeError(f"Codex CLI unavailable. Resume in a capable agent with {job}.")
    task = (f"Produce one GremlinTexts Short using existing private job "
            f"{job.relative_to(ROOT)}. Read .agents/skills/gremlin-texts/SKILL.md. "
            "Automatically select one original topic after reviewing available history. "
            "Reserve it using python -m gremlin choose JOB with the premise on stdin "
            "(replace JOB with the assigned job path). Never ask for an idea. "
            "Complete production privately, never publish or commit. "
            "Report unavailable capabilities honestly.")
    with (job/"production.log").open("w") as log:
        result = subprocess.run(["codex","exec","--ephemeral","--sandbox","workspace-write","-"],
                                input=task,text=True,cwd=ROOT,stdout=subprocess.PIPE,stderr=log)
    if result.returncode:
        raise RuntimeError(f"Production agent failed. See private log in {job}")
    if (job/"qa.json").exists():
        print(job/"Short.mp4")
        print(delivery(job))
    else:
        print("REVIEW — No checked MP4 was produced.")
        print(result.stdout.strip())


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=["history","new","choose","plan","hook","render","report"])
    parser.add_argument("job", nargs="?", type=Path)
    args = parser.parse_args()
    if not args.command:
        return start()
    if args.command=="history":
        print(json.dumps(prior_topics(), ensure_ascii=False, indent=2))
        return
    if args.command=="new":
        print(new_job(sys.stdin.read()).relative_to(ROOT))
        return
    if not args.job or not args.job.is_dir() or not args.job.resolve().is_relative_to(PRIVATE):
        parser.error("Use an existing .private job directory")
    if args.command=="choose":
        print(choose_topic(args.job, sys.stdin.read()).relative_to(ROOT))
    elif args.command=="report":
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
