"""Layout once per group. An entrance never reflows the preceding messages."""
from dataclasses import dataclass
from functools import lru_cache
import math
import os
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import FPS

WIDTH, PHOTO = 886, 558
BLUE, GRAY = "#1389FF", "#262628"


@lru_cache(None)
def font(size=42, emoji=False):
    family = "Noto Color Emoji" if emoji else "Inter"
    path = os.getenv("EMOJI_FONT" if emoji else "INTER_FONT")
    if not path:
        path = subprocess.check_output(
            ["fc-match", "-f", "%{file}", family + ":style=Regular"], text=True)
    face = ImageFont.truetype(path, 109 if emoji else size)
    if face.getname()[0] != family:
        raise ValueError(f"Install {family} Regular. Found {face.getname()} instead.")
    if not emoji:
        if hasattr(face, "get_variation_names"):
            try:
                face.set_variation_by_name("Regular")
            except OSError:
                pass
        if face.getname()[1] != "Regular":
            raise ValueError("Inter Regular is required")
    return face


def runs(text):
    """Separate ordinary text from color glyphs, preserving flags and ZWJ sequences."""
    start = i = 0
    while i < len(text):
        cp = ord(text[i])
        if not (0x1F000 <= cp <= 0x1FAFF or 0x2600 <= cp <= 0x27BF
                or text[i+1:i+2] in ("\ufe0f", "\u20e3")):
            i += 1
            continue
        if i > start:
            yield text[start:i], False
        start = i
        i += 1
        if 0x1F1E6 <= cp <= 0x1F1FF and i < len(text) and 0x1F1E6 <= ord(text[i]) <= 0x1F1FF:
            i += 1
        while i < len(text):
            if text[i] in "\ufe0f\u20e3" or 0x1F3FB <= ord(text[i]) <= 0x1F3FF:
                i += 1
            elif text[i] == "\u200d" and i+1 < len(text):
                i += 2
            else:
                break
        yield text[start:i], True
        start = i
    if i > start:
        yield text[start:i], False


def measure(text, size):
    return math.ceil(sum(size if color else font(size).getlength(part)
                         for part, color in runs(text)))


def write(canvas, x, center, text, size):
    for part, color in runs(text):
        if color:
            tile = Image.new("RGBA", (160, 160))
            ImageDraw.Draw(tile).text((80, 80), part, font=font(size, True),
                                      embedded_color=True, anchor="mm")
            box = tile.getbbox()
            if not box:
                raise ValueError(f"Unavailable color glyph {part!r}")
            tile = ImageOps.contain(tile.crop(box), (size, size), Image.Resampling.LANCZOS)
            canvas.paste(tile, (round(x), center-tile.height//2), tile)
            x += size
        else:
            face = font(size)
            ImageDraw.Draw(canvas).text((round(x), center), part, font=face,
                                        anchor="lm", fill="white")
            x += face.getlength(part)


def wrap(text):
    rows = []
    for word in text.split():
        if measure(word, 42) > 555:
            raise ValueError(f"Rewrite oversized word {word!r}")
        if rows and measure(rows[-1] + " " + word, 42) <= 555:
            rows[-1] += " " + word
        else:
            rows.append(word)
    return rows


def crop(path, size):
    with Image.open(path) as src:
        if min(src.size) < size:
            raise ValueError(f"{path.name} must be at least {size} px on each axis")
        return ImageOps.fit(ImageOps.exif_transpose(src).convert("RGB"),
                            (size, size), method=Image.Resampling.LANCZOS)


def header(name, avatar):
    bg = Image.new("RGB", (WIDTH, 160), "#141416")
    pen = ImageDraw.Draw(bg)
    pen.line([(61, 57), (38, 80), (61, 103)], fill=BLUE, width=7, joint="curve")
    pen.rounded_rectangle((779, 60, 829, 100), 10, outline=BLUE, width=5)
    pen.line([(830, 74), (848, 63), (848, 97), (830, 86)], fill=BLUE, width=5)
    mask = Image.new("L", (86, 86))
    ImageDraw.Draw(mask).ellipse((0, 0, 85, 85), fill=255)
    bg.paste(crop(avatar, 86), (400, 10), mask)
    w = measure(name, 32)
    if w > 650:
        raise ValueError("Use a shorter contact label")
    write(bg, (WIDTH-w)//2, 125, name, 32)
    return bg


@dataclass
class Item:
    frame: int
    side: int
    index: int
    rows: list
    image: Image.Image | None = None
    y: int = 0
    tail: bool = False

    @property
    def height(self):
        return PHOTO if self.image else 24 + 48*len(self.rows)

    @property
    def kind(self):
        return "photo" if self.image else ("send" if self.side else "receive")

    def draw(self, bg, age):
        # Four entrance frames, fully visible on frame zero for the opener.
        delta = 0 if not self.frame else round(52*max(0, 1-(age+1)/4)**3)
        w = PHOTO if self.image else 50 + max(measure(s, 42) for s in self.rows)
        x = WIDTH-33-w+delta if self.side else 33-delta
        y, h = self.y, self.height
        draw = ImageDraw.Draw(bg)
        if self.image:
            mask = Image.new("L", (PHOTO, PHOTO))
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, PHOTO-1, PHOTO-1), 34, fill=255)
            bg.paste(self.image, (x, y), mask)
            return
        shade = BLUE if self.side else GRAY
        draw.rounded_rectangle((x, y, x+w-1, y+h-1), 34, fill=shade)
        if self.tail:
            # Two quadratic arcs join the rounded corner to the tip.
            points = []
            for a, b, c in [((1, 35), (1, 9), (-10, 1)), ((-10, 1), (7, 2), (23, 12))]:
                for j in range(13):
                    t = j/12
                    dx, dy = [(1-t)**2*u + 2*t*(1-t)*v + t*t*q for u,v,q in zip(a,b,c)]
                    points.append((x+w-1-dx if self.side else x+dx, y+h-dy))
            draw.polygon(points, fill=shade)
        for j, row in enumerate(self.rows):
            write(bg, x+25, y+36+j*48, row, 42)


@dataclass
class Group:
    top: int
    banner: Image.Image | None
    items: list

    def render(self, frame):
        shown = [i for i in self.items if i.frame <= frame]
        last = shown[-1]
        bg = Image.new("RGB", (WIDTH, last.y+last.height+22))
        if self.banner:
            bg.paste(self.banner)
        for item in shown:
            item.draw(bg, frame-item.frame)
        return bg


def layout(job, scene, starts, count):
    photos = {p["before"]: p for p in scene["photos"]}
    if len(photos) != len(scene["photos"]) or 0 not in photos:
        raise ValueError("Use distinct photo positions, beginning at line index 0")
    groups, seen, times = [], set(), []
    for k, ((side, text), onset) in enumerate(zip(scene["lines"], starts, strict=True)):
        frame = round(onset*FPS)
        if k in photos:
            photo = photos[k]
            img = crop(job/photo["file"], PHOTO)
            if img.tobytes() in seen:
                raise ValueError("Repeated photo crop")
            seen.add(img.tobytes())
            when = round(photo.get("at", onset)*FPS)
            if (not k and when != 0) or (k and not round(starts[k-1]*FPS) < when <= frame):
                raise ValueError(f"Photo at line {k} is out of order")
            times.append(when/FPS)
            group = Group(338 if k else 222,
                          None if k else header(scene["cast"][0], job/"avatar.png"), [])
            groups.append(group)
            group.items.append(Item(when, photo["side"], k, [], img, 18 if k else 178))
        item = Item(frame, side, k, wrap(text))
        prev = groups[-1].items[-1]
        item.y = prev.y + prev.height + (8 if side == prev.side else 14)
        if groups[-1].top + item.y + item.height + 22 >= 1400:
            if prev.image:
                raise ValueError(f"Shorten line {k} so it fits with the photo")
            groups.append(Group(454, None, []))
            item.y = 18
            if 454 + item.y + item.height + 22 >= 1400:
                raise ValueError(f"Shorten line {k} to fit")
        groups[-1].items.append(item)
    if len(times) != len(photos):
        raise ValueError("Invalid photo line index")
    for t, (lo, hi) in zip(times, [(0,5), (15,30), (30,45)]):
        if not lo <= t <= hi:
            raise ValueError(f"Photo at {t:.2f}s outside {lo}–{hi}s")
    for j, group in enumerate(groups):
        end = groups[j+1].items[0].frame if j+1 < len(groups) else count
        if group.items[0].image and end-group.items[0].frame < 2*FPS:
            raise ValueError("Photo needs at least two seconds of reading time")
        for i, item in enumerate(group.items):
            item.tail = i == len(group.items)-1 or item.side != group.items[i+1].side
    return groups


def panel_stream(groups, count, path):
    """Record only changed states. Retain small independent references for encoded QA."""
    refs = {}
    with path.open("wb") as out:
        for j, group in enumerate(groups):
            end = groups[j+1].items[0].frame if j+1 < len(groups) else count
            frames = {i.frame+n for i in group.items for n in range(4 if i.frame else 1)}
            for f in sorted(frames):
                if f >= end:
                    continue
                pic = group.render(f)
                out.write(f"{f} {group.top} {pic.height}\n".encode())
                out.write(pic.tobytes())
                # Compare complete 4x4 blocks aligned to the *screen* pixel grid.
                # The panel starts at x=97 and every top is 2 mod 4.
                inner = pic.crop((3, 2, 883, pic.height-(pic.height-2)%4))
                refs[f] = (group.top+2, inner.resize((220, inner.height//4), Image.Resampling.BOX))
    return refs
