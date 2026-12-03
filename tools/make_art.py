#!/usr/bin/env python3
"""
Generates every animation and picture of the Lowkey app. Nothing is read from disk and nothing is random: each
pixel is computed here, so two runs give identical files.

    src/animations/lowkey.anim   idle, remind, ready, rise, hold, fall, rest, flick, done
    src/images/back_idle.png, back_hold.png, back_rest.png, back_done.png
                                 the big orb of the back display, 56x72, gray + alpha
    src/images/icon_source.png   16x16 RGBA, the orb the app icons are made from
    docs/img/hero.png            lift, hold and rest side by side for the info page, 4x, transparent around them
    tools/sheets/*.png           every section enlarged, to look at without a bar (not committed)

The animation is 72x16 at 25 fps for the front display. Run it with the workspace's Python (3.14 + Pillow):

    ../../.tools/venv/bin/python tools/make_art.py

The .anim file is packed with the firmware's own encoder (scripts/seq2anim.py). FIRMWARE points at a copy of
busybar-firmware; without it the copy in <workspace>/.tools is used.

The art is one orb, and nothing else: a disc that is either relaxed or held.
  relaxed  a wide, cool blue disc, 12 px across, low on the display (x 3..14, y 3..14), glowing from its middle
  held     a tight, warm amber core, 6 px across, lifted four rows (x 6..11, y 2..7), with a short mark left on
           the bottom row under it and two sparks that circle it once a second
Everything stays in x 0..17 in every frame of every section; from x 18 on the frames are transparent, that is the
app's text.
  idle    a smaller, dimmer disc (10 px), asleep: its glow swells and fades once in four seconds
  remind  the idle disc lights up, swells to the relaxed size and sends out one ring, then is calm again
  ready   the relaxed disc flashes and sends out a ring on frame 0, and is back at rest's first frame by frame 12
  rise    the disc pulls in to the core and lifts, blue through violet to amber; the core flashes as it
          arrives (frame 7) and the sparks light on the last frame, which is hold's first frame
  hold    the core, its outline still; its middle brightens once a second and the two sparks go round
  fall    the core lets go at once, sinks and widens: starts on hold's first frame, is down by frame 10 and
          ends on rest's first frame
  rest    the relaxed disc, its outline still; its glow swells and fades once in three seconds
  flick   up by frame 5, held as hold is until frame 24, let go on frame 25, down within a second and still
          on rest's first frame from frame 48 to 74
  done    the disc blooms, a ring and four golden twinkles go out, and it settles into idle's first frame
The outline of hold and of rest never moves, so the app can leave either loop on any frame. rise, flick and done
set out from rest's first frame, which is also where ready, fall and flick end.
The animation only uses fully opaque or fully transparent pixels and a small fixed set of colors: frames are stored
as differences, and a color seen before costs one byte.
"""

import hashlib
import json
import math
import os
import struct
import sys
import tempfile
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
APP = HERE.parent
FIRMWARE = Path(os.environ.get("FIRMWARE", Path(__file__).resolve().parents[3] / ".tools/busybar-firmware"))
SHEETS = HERE / "sheets"

W, H = 72, 16
FPS = 25
CLEAR = (0, 0, 0, 0)
ART_W = 18  # the art has x 0..17; from here on the frames are empty


def rgb(hex_color):
    """An opaque color from '#RRGGBB'."""
    red, green, blue = bytes.fromhex(hex_color.lstrip("#"))
    return (red, green, blue, 255)


class Bitmap:
    """A small picture kept as the pixels that are lit: {(x, y): color}. Everything else is transparent."""

    def __init__(self, width=W, height=H):
        self.width, self.height = width, height
        self.lit = {}

    def plot(self, x, y, color):
        """Lights one pixel; outside the picture nothing happens."""
        if 0 <= x < self.width and 0 <= y < self.height:
            self.lit[(x, y)] = color

    def picture(self):
        """The bitmap as an RGBA image."""
        im = Image.new("RGBA", (self.width, self.height), CLEAR)
        for at, color in self.lit.items():
            im.putpixel(at, color)
        return im

    def colors(self):
        return set(self.lit.values())

    def lit_in(self, first, last):
        """True if a pixel is lit in the columns first..last."""
        return any(first <= px <= last for px, _ in self.lit)

    def __eq__(self, other):
        return (self.width, self.height, self.lit) == (other.width, other.height, other.lit)


# ------------------------------------------------------------------------------------------------------- the orb

# Every color has one channel near full: on the LEDs a dark color is as good as off.
C_DEEP, C_MID, C_LIGHT, C_GLINT = rgb("#1E50E0"), rgb("#2C9CFF"), rgb("#78DCFF"), rgb("#E4FAFF")
W_DEEP, W_MID, W_LIGHT, W_GLINT = rgb("#E0481E"), rgb("#FF8C28"), rgb("#FFCC50"), rgb("#FFF6D0")
M_DEEP, M_MID, M_LIGHT = rgb("#8C4CE0"), rgb("#D070E0"), rgb("#FFA8C8")

# A look is four colors from the outside in: rim, body, core, and the spot in the very middle.
ASLEEP = (C_DEEP, C_DEEP, C_MID, C_LIGHT)
COOL = (C_DEEP, C_MID, C_LIGHT, C_GLINT)
BLOOM = (C_MID, C_LIGHT, C_GLINT, C_GLINT)
MIXED = (M_DEEP, M_MID, M_LIGHT, M_LIGHT)
WARM = (W_MID, W_LIGHT, W_GLINT, W_GLINT)

CX = 9.0  # the orb's middle is the line between columns 8 and 9
LOW_Y, LOW_R = 9.0, 6.0  # relaxed: rows 3..14
HIGH_Y, HIGH_R = 5.0, 3.0  # held: rows 2..7
IDLE_R = 5.0  # asleep: rows 4..13
LOW_CORE, HIGH_CORE = 1.6, 0.8  # the radius of the bright middle at its smallest
MARK = range(7, 11)  # the columns of the mark the lifted core leaves on the bottom row
SPARK_REACH = 4.6  # the two sparks circle the core at this distance
ROUND_RADII = (6.0, 5.4, 5.0, 4.4, 4.0, 3.0)  # the radii that give a round disc on the pixels, without a pointed top


def draw_orb(canvas, cy, radius, look, core=0.0, spot=0.0):
    """A disc around (CX, cy): a rim one pixel wide, a body, a core of radius `core` and a spot of radius `spot`."""
    rim_tone, body_tone, core_tone, spot_tone = look
    for y in range(canvas.height):
        for x in range(canvas.width):
            far = math.hypot(x + 0.5 - CX, y + 0.5 - cy)
            if far > radius + 0.01:
                continue
            if far <= spot:
                tone = spot_tone
            elif far <= core:
                tone = core_tone
            elif far > radius - 1.0:
                tone = rim_tone
            else:
                tone = body_tone
            canvas.plot(x, y, tone)


def draw_ring(canvas, cy, radius, tone):
    """A circle one pixel wide around (CX, cy)."""
    for y in range(canvas.height):
        for x in range(ART_W):
            if abs(math.hypot(x + 0.5 - CX, y + 0.5 - cy) - radius) <= 0.5:
                canvas.plot(x, y, tone)


def twinkle(canvas, x, y, size, tones=(W_LIGHT, W_GLINT)):
    """A sparkle: nothing, a dot, or a small plus with a bright middle."""
    arm, middle = tones
    if size == 1:
        canvas.plot(x, y, arm)
    elif size == 2:
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            canvas.plot(x + dx, y + dy, arm)
        canvas.plot(x, y, middle)


def swell(k, loop):
    """0 at the start of a loop, 1 in its middle, 0 at its end: a breath."""
    return 0.5 - 0.5 * math.cos(2 * math.pi * k / loop)


def ease_out(t):
    return 1 - (1 - t) ** 3


def ease_out_soft(t):
    return 1 - (1 - t) ** 2


def ease_in_out(t):
    return t * t * (3 - 2 * t)


def relaxed(core=LOW_CORE, spot=0.0, look=COOL):
    """The relaxed disc."""
    canvas = Bitmap()
    draw_orb(canvas, LOW_Y, LOW_R, look, core, spot)
    return canvas


def asleep(core=LOW_CORE, spot=0.0):
    """The idle disc."""
    canvas = Bitmap()
    draw_orb(canvas, LOW_Y, IDLE_R, ASLEEP, core, spot)
    return canvas


def core_only(core=HIGH_CORE):
    """The held core over its mark, without the sparks."""
    canvas = Bitmap()
    for x in MARK:
        canvas.plot(x, H - 1, W_DEEP)
    draw_orb(canvas, HIGH_Y, HIGH_R, WARM, core)
    return canvas


def held(k=0):
    """The held core at frame k of its one-second loop."""
    canvas = core_only(HIGH_CORE + 0.9 * swell(k, HOLD_FRAMES))
    turn = 2 * math.pi * (k % HOLD_FRAMES) / HOLD_FRAMES
    for side in (0, math.pi):  # rounded first: a sine of 1e-16 must not pick the row above
        x = round(CX + SPARK_REACH * math.cos(turn + side), 6)
        y = round(HIGH_Y + SPARK_REACH * math.sin(turn + side), 6)
        canvas.plot(math.floor(x), math.floor(y), W_MID)
    return canvas


def between(lift):
    """The orb on its way: lift 0 is rest's first frame, lift 1 the held core without its sparks."""
    if lift <= 0:
        return relaxed()
    canvas = Bitmap()
    look = COOL if lift < 0.2 else MIXED if lift < 0.6 else WARM
    if lift > 0.8:
        for x in MARK:
            canvas.plot(x, H - 1, W_DEEP)
    cy = math.floor(LOW_Y + (HIGH_Y - LOW_Y) * lift + 0.5)  # whole rows: the disc stays round on its way
    wanted = LOW_R + (HIGH_R - LOW_R) * lift
    radius = min(ROUND_RADII, key=lambda nice: abs(nice - wanted))
    draw_orb(canvas, cy, radius, look, LOW_CORE + (HIGH_CORE - LOW_CORE) * lift)
    return canvas


# ------------------------------------------------------------------------------------------------- the sections

IDLE_FRAMES, REMIND_FRAMES, READY_FRAMES, RISE_FRAMES, HOLD_FRAMES = 100, 40, 25, 12, 25
FALL_FRAMES, REST_FRAMES, FLICK_FRAMES, DONE_FRAMES = 12, 75, 75, 40
FLICK_UP, FLICK_RELEASE, FLICK_DOWN = 6, 25, 57  # held from frame 5, let go on frame 25, the release is drawn until frame 56


def idle_frame(k):
    glow = swell(k, IDLE_FRAMES)
    return asleep(LOW_CORE + 1.6 * glow, 0.8 if glow > 0.9 else 0.0)


def idle():
    return [idle_frame(k) for k in range(IDLE_FRAMES)]


def remind_frame(k):
    k %= REMIND_FRAMES
    glow = k / 8 if k <= 8 else max(0.0, 1 - (k - 8) / 16)  # up in a third of a second, down in two thirds
    if glow < 0.2:
        canvas = asleep()
    elif glow < 0.5:
        canvas = Bitmap()
        draw_orb(canvas, LOW_Y, IDLE_R, COOL, LOW_CORE + 2.2 * glow)
    else:
        canvas = relaxed(LOW_CORE + 2.2 * glow, 0.8 if glow > 0.8 else 0.0)
    for first, radius, tone in ((8, 7.2, C_MID), (11, 7.8, C_MID), (14, 8.3, C_DEEP), (17, 8.6, C_DEEP)):
        if first <= k < first + 3:
            draw_ring(canvas, LOW_Y, radius, tone)
    return canvas


def remind():
    return [remind_frame(k) for k in range(REMIND_FRAMES)]


def ready_frame(k):
    k %= READY_FRAMES
    glow = ease_in_out(max(0.0, 1 - k / 12))
    canvas = relaxed(LOW_CORE + 2.4 * glow, 0.8 if glow > 0.6 else 0.0)
    for first, radius, tone in ((0, 7.2, C_MID), (2, 7.8, C_MID), (4, 8.3, C_DEEP), (6, 8.6, C_DEEP)):
        if first <= k < first + 2:
            draw_ring(canvas, LOW_Y, radius, tone)
    return canvas


def ready():
    return [ready_frame(k) for k in range(READY_FRAMES)]


def rise():
    """From rest's first frame to hold's first frame: fast at first; the core flashes as it arrives, then the sparks come."""
    frames = [between(ease_out_soft((i + 1) / RISE_FRAMES)) for i in range(RISE_FRAMES - 1)]
    arrival = frames.index(core_only())
    frames[arrival : arrival + 2] = [core_only(HIGH_CORE + 0.9)] * 2
    return frames + [held(0)]


def hold():
    return [held(k) for k in range(HOLD_FRAMES)]


def fall():
    """From hold's first frame to rest's first frame."""
    return [held(0)] + [between(1 - ease_out_soft(i / (FALL_FRAMES - 1))) for i in range(1, FALL_FRAMES)]


def rest_frame(k):
    glow = swell(k, REST_FRAMES)
    return relaxed(LOW_CORE + 2.0 * glow, 0.8 if glow > 0.85 else 0.0)


def rest():
    return [rest_frame(k) for k in range(REST_FRAMES)]


def flick():
    """One quick lift: up at once, held for the rest of the first second, then two seconds to let go and settle."""
    frames = [between(ease_out_soft((i + 1) / FLICK_UP)) for i in range(FLICK_UP - 1)]
    frames += [held(k) for k in range(FLICK_RELEASE - len(frames))]
    span = FLICK_DOWN - FLICK_RELEASE + 1
    frames += [between(1 - ease_out((i + 1) / (span + 1))) for i in range(1, span)]
    frames += [relaxed()] * (FLICK_FRAMES - len(frames))
    return frames


# done, frame by frame: the disc's radius, look, core and spot. It blooms, glows, then goes to sleep.
BLOOMING = [(6.0, COOL, 2.4, 0.0), (6.5, COOL, 3.2, 0.8), (7.0, BLOOM, 2.0, 0.0), (7.0, BLOOM, 3.0, 0.0), (7.0, BLOOM, 3.6, 0.0), (7.0, BLOOM, 3.6, 0.0)]
SETTLING = [(6.5, BLOOM, 3.0, 0.0), (6.5, BLOOM, 2.4, 0.0), (6.0, BLOOM, 2.0, 0.0), (6.0, COOL, 3.8, 1.6), (6.0, COOL, 3.6, 0.8)]
DONE_RINGS = ((4, 8.3, C_LIGHT), (6, 8.6, C_MID), (8, 8.6, C_MID), (10, 8.6, C_DEEP))  # first frame, radius, color; two frames each
DONE_TWINKLES = ((2, 2, 7), (15, 1, 11), (16, 13, 15), (1, 14, 19))  # x, y, first frame
TWINKLE_SIZES = (1, 1, 2, 2, 2, 2, 1, 1)
DONE_ASLEEP = 31  # idle's first frame from here on


def done_frame(k):
    canvas = Bitmap()
    if k < len(BLOOMING):
        radius, look, core, spot = BLOOMING[k]
    elif k < len(BLOOMING) + len(SETTLING):
        radius, look, core, spot = SETTLING[k - len(BLOOMING)]
    elif k < 24:
        radius, look, core, spot = 6.0, COOL, 3.6 - 0.15 * (k - 11), 0.8 if k < 16 else 0.0
    elif k < DONE_ASLEEP:
        radius, look, core, spot = (6.0 if k < 26 else 5.5 if k < 28 else 5.0), (COOL if k < 28 else ASLEEP), LOW_CORE, 0.0
    else:
        return asleep()
    draw_orb(canvas, LOW_Y, radius, look, core, spot)
    for first, reach, tone in DONE_RINGS:
        if first <= k < first + 2:
            draw_ring(canvas, LOW_Y, reach, tone)
    for x, y, first in DONE_TWINKLES:
        if first <= k < first + len(TWINKLE_SIZES):
            twinkle(canvas, x, y, TWINKLE_SIZES[k - first])
    return canvas


def done():
    return [done_frame(k) for k in range(DONE_FRAMES)]


# ------------------------------------------------------------------------------------------- the back display

BACK_W, BACK_H = 56, 72
GRAY_STEPS = 15  # the back display shows 16 grays
BACK_X = 28.0
BACK_FLOOR = 67.0  # every relaxed disc rests on this row, so swapping pictures shows the lift
BACK_LOW_R, BACK_IDLE_R, BACK_HIGH_R = 23.0, 18.0, 10.0
BACK_HIGH_Y = 19.0


def star(x, y, cx, cy, reach):
    """Inside a four-pointed sparkle."""
    return math.sqrt(abs(x - cx)) + math.sqrt(abs(y - cy)) <= math.sqrt(reach)


def glow_disc(x, y, radius, middle, edge, rim=None):
    """A disc resting on the floor that is brightest in its middle; `rim` is the gray of its outer two pixels."""
    far = math.hypot(x - BACK_X, y - (BACK_FLOOR - radius))
    if far > radius:
        return None
    if rim is not None and far > radius - 2.0:
        return rim
    return edge + (middle - edge) * (1 - far / radius) ** 1.4


def back_idle(x, y):
    return glow_disc(x, y, BACK_IDLE_R, 136, 34, rim=102)


def back_rest(x, y):
    return glow_disc(x, y, BACK_LOW_R, 255, 51, rim=153)


def back_hold(x, y):
    far = math.hypot(x - BACK_X, y - BACK_HIGH_Y)
    if far <= BACK_HIGH_R:
        return 255
    if BACK_HIGH_R + 3.0 < far <= BACK_HIGH_R + 4.5:
        return 136  # a thin halo close around the core
    if abs(x - BACK_X) <= 9.0 and BACK_FLOOR - 3.0 <= y <= BACK_FLOOR:
        return 102  # the mark it leaves on the floor, as on the front display
    return None


def back_done(x, y):
    for cx, cy, reach in ((9.5, 11.5, 7.5), (45.5, 8.5, 5.5), (50.5, 22.5, 3.5)):
        if star(x, y, cx, cy, reach):
            return 255
    return glow_disc(x, y, BACK_LOW_R, 255, 85, rim=221)


def back_image(shader, samples=4):
    """A gray + alpha picture from a shader(x, y) -> gray or None: smooth inside, a hard edge outside."""
    im = Image.new("LA", (BACK_W, BACK_H), (0, 0))
    for py in range(BACK_H):
        for px in range(BACK_W):
            tones = []
            for sy in range(samples):
                for sx in range(samples):
                    tone = shader(px + (sx + 0.5) / samples, py + (sy + 0.5) / samples)
                    if tone is not None:
                        tones.append(tone)
            if len(tones) * 2 >= samples * samples:
                gray = round(sum(tones) / len(tones) / 255 * GRAY_STEPS) * 255 // GRAY_STEPS
                im.putpixel((px, py), (gray, 255))
    return im


# ------------------------------------------------------------------------------------------ the icon and the hero


def icon():
    """The relaxed disc in mid breath, in the middle of 16x16."""
    canvas = Bitmap(16, 16)
    for (x, y), tone in relaxed(2.6, 0.8).lit.items():
        canvas.plot(x - 1, y - 1, tone)
    return canvas


# 3x5 letters for the labels of the hero: no font file is read.
GLYPHS = {
    "L": ("#..", "#..", "#..", "#..", "###"),
    "I": ("###", ".#.", ".#.", ".#.", "###"),
    "F": ("###", "#..", "##.", "#..", "#.."),
    "T": ("###", ".#.", ".#.", ".#.", ".#."),
    "H": ("#.#", "#.#", "###", "#.#", "#.#"),
    "O": ("###", "#.#", "#.#", "#.#", "###"),
    "D": ("##.", "#.#", "#.#", "#.#", "##."),
    "R": ("##.", "#.#", "##.", "#.#", "#.#"),
    "E": ("###", "#..", "##.", "#..", "###"),
    "S": ("###", "#..", "###", "..#", "###"),
}
HERO_ZOOM = 4
HERO_ARROW = rgb("#9AA0B4")
HERO_GAP = 9  # px between two cells; the arrow sits in it


def hero(cells):
    """The cells, (bitmap, label, label color), side by side with their labels under them; the rest is transparent."""
    width = len(cells) * ART_W + (len(cells) - 1) * HERO_GAP
    height = H + 2 + 5
    panel = Bitmap(width, height)
    for i, (bitmap, label, tone) in enumerate(cells):
        left = i * (ART_W + HERO_GAP)
        for (x, y), color in bitmap.lit.items():
            panel.plot(left + x, y, color)
        at = left + (ART_W - (len(label) * 4 - 1)) // 2
        for letter in label:
            for j, row in enumerate(GLYPHS[letter]):
                for dx, mark in enumerate(row):
                    if mark == "#":
                        panel.plot(at + dx, H + 2 + j, tone)
            at += 4
        if i:  # a small arrow from the cell before
            tip = left - HERO_GAP // 2
            for dx, dy in ((-2, -2), (-1, -1), (0, 0), (-1, 1), (-2, 2)):
                panel.plot(tip + dx, 8 + dy, HERO_ARROW)
    picture = panel.picture()
    return picture.resize((width * HERO_ZOOM, height * HERO_ZOOM), Image.NEAREST)


# ----------------------------------------------------------------------------------------------------- output


def firmware_encoder():
    """The firmware's .anim encoder, imported from its scripts folder."""
    scripts = FIRMWARE / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    try:
        from seq2anim import BSBAnimConverter
    except ImportError as problem:
        raise SystemExit(f"Cannot import seq2anim from {scripts}: {problem}. Point FIRMWARE at a busybar-firmware checkout.")
    return BSBAnimConverter()


def encode_anim(frames, sections, target):
    """Writes bitmaps and their (name, first, last) sections as one .anim file; returns its size in bytes."""
    encoder = firmware_encoder()
    meta = {"fps": FPS, "color_mode": "argb8888", "sections": [{"name": n, "start": a, "end": b} for n, a, b in sections]}
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="lowkey-frames-") as scratch:
        folder = Path(scratch)
        (folder / "meta.json").write_text(json.dumps(meta))
        for index, frame in enumerate(frames):
            frame.picture().save(folder / f"frame_{index}.png")
        encoder.convert_dir(folder, target)
    return target.stat().st_size


GUTTER = 4  # px between the tiles of a sheet
SHEET_GROUND = (40, 40, 60)
WINDOW = (0, 0, 20, 16)  # the part of a frame the sheets show


def tile(bitmap, zoom=1, window=None, leds=False):
    """A bitmap as it looks on the unlit display, optionally cut to a window (left, top, right, bottom) and enlarged.
    With `leds` every pixel is a dot with a dark gap around it, as on the matrix."""
    lit = bitmap.picture()
    seen = Image.new("RGB", lit.size, (0, 0, 0))
    seen.paste(lit, mask=lit)
    if window:
        seen = seen.crop(window)
    if zoom == 1:
        return seen
    big = seen.resize((seen.width * zoom, seen.height * zoom), Image.NEAREST)
    if leds:
        for y in range(big.height):
            for x in range(big.width):
                if x % zoom in (0, zoom - 1) or y % zoom in (0, zoom - 1):
                    big.putpixel((x, y), (0, 0, 0))
    return big


def contact_sheet(frames, target, zoom=6, columns=None, window=WINDOW):
    """An animation as one picture: its frames in reading order, `columns` to a line."""
    columns = columns or (12 if len(frames) <= 40 else 15)
    tiles = [tile(frame, zoom, window) for frame in frames]
    step_x, step_y = tiles[0].width + GUTTER, tiles[0].height + GUTTER
    board = Image.new("RGB", (columns * step_x, -(-len(tiles) // columns) * step_y), SHEET_GROUND)
    for index, picture in enumerate(tiles):
        line, column = divmod(index, columns)
        board.paste(picture, (column * step_x, line * step_y))
    target.parent.mkdir(parents=True, exist_ok=True)
    board.save(target)


def states_sheet(shown, target):
    """One frame of each state side by side at 1x, 2x and as 8x LEDs: how they read at a glance, and how they differ."""
    step = 20 * 8 + GUTTER
    board = Image.new("RGB", (len(shown) * step, 16 + 8 + 32 + 8 + 128), SHEET_GROUND)
    for i, frame in enumerate(shown):
        board.paste(tile(frame, 1, WINDOW), (i * step, 0))
        board.paste(tile(frame, 2, WINDOW), (i * step, 24))
        board.paste(tile(frame, 8, WINDOW, leds=True), (i * step, 64))
    board.save(target)


def back_sheet(images, target, scale=4):
    """The back pictures on the unlit display, enlarged and at their own size."""
    step = BACK_W * scale + 8
    out = Image.new("RGB", (len(images) * step, BACK_H * scale + 8 + BACK_H), SHEET_GROUND)
    for i, im in enumerate(images):
        on_black = Image.new("LA", im.size, (0, 255))
        on_black.alpha_composite(im)
        on_black = on_black.convert("RGB")
        out.paste(on_black.resize((BACK_W * scale, BACK_H * scale), Image.NEAREST), (i * step, 0))
        out.paste(on_black, (i * step, BACK_H * scale + 8))
    out.save(target)


ONE_SHOT = {"rise": 12, "fall": 12, "flick": 75, "done": 40}  # frames
LOOP_MS = {"idle": (2000, 4000), "remind": (1000, 2000), "ready": (1000, 1000), "hold": (1000, 2000), "rest": (2000, 3000)}


def write_anim(stem, named):
    """Checks the frames of the animation, packs them into src/animations/<stem>.anim and writes its sheets."""
    for name, part in named:
        for i, frame in enumerate(part):
            assert frame.width == W and frame.height == H
            assert all(color[3] == 255 for color in frame.colors()), f"{name}: a half transparent pixel"
            assert not frame.lit_in(ART_W, W - 1), f"{name} frame {i} draws where the text goes"
        if name in LOOP_MS:
            low, high = LOOP_MS[name]
            assert low <= len(part) * 1000 // FPS <= high, f"{name} is {len(part)} frames"
        else:
            assert len(part) == ONE_SHOT[name], f"{name} is {len(part)} frames"

    frames, sections = [], []
    for name, part in named:
        sections.append((name, len(frames), len(frames) + len(part) - 1))
        frames += part
    anim = APP / f"src/animations/{stem}.anim"
    size = encode_anim(frames, sections, anim)

    # Read the file back: its header and its sections.
    data = anim.read_bytes()
    head = "<8s BBBB HHBB II II"
    sig, _flags, width, height, mode, _mm, _mp, fps, _pad, _sections_len, _frames_len, section_count, frame_count = struct.unpack_from(head, data)
    assert (sig, width, height, mode, fps, frame_count) == (b"bicycle1", W, H, 2, FPS, len(frames))
    found, at = [], struct.calcsize(head)
    for _ in range(section_count):
        start, end, _offs = struct.unpack_from("<III", data, at)
        stop = data.index(b"\0", at + 12)
        found.append((data[at + 12 : stop].decode(), start, end))
        at = stop + 1
    assert found == [("default", 0, len(frames) - 1)] + sections, found

    colors = set().union(*(frame.colors() for frame in frames))
    print(f"src/animations/{stem}.anim: {W}x{H}, {FPS} fps, {len(frames)} frames, {len(colors)} colors, {size} bytes")
    with tempfile.TemporaryDirectory(prefix="lowkey-size-") as tmp:
        for (name, first, last), (_, part) in zip(sections, named):
            alone = encode_anim(part, [], Path(tmp) / f"{name}.anim")
            kind = "one-shot" if name in ONE_SHOT else "loop"
            print(f"  {name:<7} frames {first:>3}..{last:<3} {len(part):>3} frames  {len(part) * 1000 // FPS:>4} ms  {kind:<8} ~{alone} bytes")
    print("  colors: " + " ".join(sorted("#%02X%02X%02X" % color[:3] for color in colors)))

    for name, part in named:
        contact_sheet(part, SHEETS / f"{stem}-{name}.png")
    return anim


def main():
    SHEETS.mkdir(parents=True, exist_ok=True)
    written = []

    named = [("idle", idle()), ("remind", remind()), ("ready", ready()), ("rise", rise()), ("hold", hold()), ("fall", fall()), ("rest", rest()), ("flick", flick()), ("done", done())]
    part = dict(named)
    low, high = part["rest"][0], part["hold"][0]

    # The joins the app relies on.
    assert part["rise"][-1] == high, "rise must end on hold's first frame"
    assert part["fall"][0] == high, "fall must start on hold's first frame"
    assert part["fall"][-1] == low, "fall must end on rest's first frame"
    assert part["flick"][-1] == low, "flick must end on rest's first frame"
    assert part["done"][-1] == part["idle"][0], "done must end on idle's first frame"
    # The joins it will make as well: ready, then rise or flick; one flick after another; the last one, then done.
    assert part["ready"][-1] == low, "ready must settle on rest's first frame"
    assert part["remind"][0] == part["idle"][0], "remind must start as idle does"
    assert part["flick"][FLICK_UP - 1] == high, "flick must reach the held core on frame 5"
    assert all(part["flick"][i] == part["hold"][i - FLICK_UP + 1] for i in range(FLICK_UP - 1, FLICK_RELEASE)), "flick holds as hold does"
    assert part["flick"][FLICK_RELEASE] != part["flick"][FLICK_RELEASE - 1], "flick must let go on frame 25"
    assert all(frame == low for frame in part["flick"][48:]), "flick must be still, on rest's first frame, from frame 48"
    assert between(0.0) == low, "rise, flick and done set out from rest's first frame"
    # Loops close: the frame after the last one is the first one.
    for name, frame_at, count in (("idle", idle_frame, IDLE_FRAMES), ("remind", remind_frame, REMIND_FRAMES), ("ready", ready_frame, READY_FRAMES), ("hold", held, HOLD_FRAMES), ("rest", rest_frame, REST_FRAMES)):
        assert frame_at(count) == frame_at(0) == part[name][0], f"{name} does not close"
    # The outline of hold and of rest never moves (hold's two sparks apart), so either loop can be left on any frame.
    assert all(set(frame.lit) == set(low.lit) for frame in part["rest"]), "rest's outline moves"
    core = {at for at, tone in high.lit.items() if tone != W_MID or math.hypot(at[0] + 0.5 - CX, at[1] + 0.5 - HIGH_Y) <= HIGH_R}
    assert all(core <= set(frame.lit) and len(frame.lit) == len(core) + 2 for frame in part["hold"]), "hold's outline moves"
    # Held and relaxed differ in size, place and color.
    assert not (high.colors() & low.colors()) and len(high.lit) * 2 <= len(low.lit)

    written.append(write_anim("lowkey", named))
    states = [part["idle"][0], part["idle"][50], part["remind"][8], part["ready"][0], low, part["rest"][37], part["rise"][2], part["rise"][5], high, part["hold"][12], part["fall"][6], part["flick"][2], part["flick"][32], part["done"][4], part["done"][13]]
    states_sheet(states, SHEETS / "states.png")

    images = APP / "src/images"
    images.mkdir(parents=True, exist_ok=True)
    backs = {
        "back_idle.png": back_image(back_idle),
        "back_hold.png": back_image(back_hold),
        "back_rest.png": back_image(back_rest),
        "back_done.png": back_image(back_done),
    }
    for name, im in backs.items():
        assert im.size == (BACK_W, BACK_H) and im.mode == "LA"
        im.save(images / name, optimize=True)

    picture = icon()
    picture.picture().save(images / "icon_source.png", optimize=True)

    for name in [*backs, "icon_source.png"]:
        with Image.open(images / name) as im:
            print(f"src/images/{name}: {im.size[0]}x{im.size[1]} {im.mode}, {(images / name).stat().st_size} bytes")
        written.append(images / name)
    back_sheet(list(backs.values()), SHEETS / "back.png")
    tile(picture, 16).save(SHEETS / "icon.png")

    banner = hero([(part["rise"][3], "LIFT", M_DEEP), (high, "HOLD", W_DEEP), (part["rest"][30], "REST", C_DEEP)])
    target = APP / "docs/img/hero.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    banner.save(target, optimize=True)
    print(f"docs/img/hero.png: {banner.size[0]}x{banner.size[1]} {banner.mode}, {target.stat().st_size} bytes")
    written.append(target)
    on_white = Image.new("RGBA", (banner.width + 32, banner.height + 32), (255, 255, 255, 255))
    on_white.alpha_composite(banner, (16, 16))
    on_dark = Image.new("RGBA", on_white.size, (24, 26, 34, 255))
    on_dark.alpha_composite(banner, (16, 16))
    both = Image.new("RGB", (on_white.width, on_white.height * 2))
    both.paste(on_white.convert("RGB"), (0, 0))
    both.paste(on_dark.convert("RGB"), (0, on_white.height))
    both.save(SHEETS / "hero-on-white.png")

    digest = hashlib.sha256()
    for path in written:
        digest.update(path.read_bytes())
    print(f"sheets in tools/sheets/; sha256 of the art {digest.hexdigest()[:16]}")


if __name__ == "__main__":
    main()
