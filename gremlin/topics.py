"""Private topic history and atomic reservation; no network or creative provider."""
from contextlib import contextmanager
from difflib import SequenceMatcher
import fcntl
from pathlib import Path
import re
import secrets
import unicodedata


def normalize(topic):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", topic).casefold()))


def similar(left, right):
    a, b = normalize(left), normalize(right)
    if not a or not b:
        return False
    if a == b:
        return True
    x, y = set(a.split()), set(b.split())
    return (min(len(x), len(y)) >= 5 and
            (len(x & y)/len(x | y) >= .8 or
             SequenceMatcher(None, a, b, autojunk=False).ratio() >= .90))


def history(private):
    """Keep existing job records and optional imported prior topics private."""
    for path in sorted(private.glob("*/idea.txt")):
        if path.is_file() and not path.is_symlink() and not path.parent.is_symlink():
            premise = path.read_text(encoding="utf-8").strip()
            if premise:
                yield premise
    prior = private/"prior-topics.txt"
    if prior.is_file() and not prior.is_symlink():
        yield from (line.strip() for line in prior.read_text(encoding="utf-8").splitlines()
                    if line.strip())


@contextmanager
def locked(private):
    private.mkdir(parents=True, mode=0o700, exist_ok=True)
    with (private/".topics.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def allocate(private):
    private.mkdir(parents=True, mode=0o700, exist_ok=True)
    job = private/secrets.token_hex(8)
    job.mkdir(mode=0o700)
    (job/"seed").write_text(str(secrets.randbits(32)))
    return job


def reserve(private, premise, job=None):
    premise = " ".join(premise.split())
    if not normalize(premise):
        raise ValueError("Missing selected topic")
    with locked(private):
        if job is not None:
            job = Path(job).resolve()
            if job.parent != private.resolve() or not job.is_dir() or not (job/"seed").is_file():
                raise ValueError("Use an existing private production job")
            record = job/"idea.txt"
            if record.exists() or record.is_symlink():
                if not record.is_symlink() and normalize(record.read_text(encoding="utf-8")) == normalize(premise):
                    return job
                raise ValueError("This job already has a reserved topic; resume it")
        if any(similar(premise, previous) for previous in history(private)):
            raise ValueError("Repeated or near-duplicate topic; select a different premise")
        if job is None:
            job = allocate(private)
        # All reservations use the same lock and never overwrite a prior topic.
        with (job/"idea.txt").open("x", encoding="utf-8") as record:
            record.write(premise)
        return job
