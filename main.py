#!/usr/bin/env python3
"""World's Worst Guard Dog: The Snack Heist.

A program that draws one original, completely wordless comedy image and
writes it to /output/entry.png (1024x1024, <= 1 MiB).

The scene: a big, dopey, overly friendly golden guard dog stands on its
hind legs with its front paws on the kitchen counter, beaming with pride
while a tiny raccoon on the counter stuffs its cheeks with cookies from a
tipped-over cookie jar. The dog is helping the heist, not stopping it.

Pure Python standard library only: a small scanline rasterizer renders at
2x supersampling and downsamples, and a tiny PNG encoder writes the file.
No network, no randomness, no timestamps, no third-party packages, so two
runs produce byte-identical output.
"""

import math
import os
import struct
import zlib

W = 1024          # output width/height in pixels
SS = 2            # supersampling factor
CW = W * SS       # canvas width in pixels

# ---------------------------------------------------------------- rasterizer

# Palette (R, G, B).
INK = (74, 46, 20)        # dark brown outline
WALL_TOP = (249, 235, 201)
WALL_BOT = (243, 220, 166)
FLOOR = (192, 138, 78)
FLOOR_LINE = (168, 116, 60)
COUNTER_TOP = (181, 126, 66)
COUNTER_FRONT = (150, 104, 58)
COUNTER_EDGE = (122, 82, 42)
SKY = (174, 220, 240)
SUN = (255, 215, 110)
CLOUD = (255, 255, 255)
FRAME = (255, 252, 244)
DOG = (232, 169, 79)
DOG_DARK = (201, 138, 53)
DOG_CREAM = (247, 223, 174)
TONGUE = (240, 130, 140)
MOUTH = (96, 44, 34)
NOSE = (58, 36, 24)
BLUSH = (244, 170, 150)
COLLAR = (198, 64, 60)
TAG = (255, 210, 90)
RAC = (154, 160, 168)
RAC_DARK = (58, 58, 58)
RAC_CREAM = (232, 226, 214)
COOKIE = (138, 90, 43)
COOKIE_CHIP = (74, 44, 20)
JAR = (215, 230, 236)
JAR_EDGE = (150, 175, 185)
LID = (212, 164, 74)
SHADOW = (0, 0, 0)  # used only as a darkening tint via pre-blended colors
SHADOW_FLOOR = (172, 122, 66)
SHADOW_COUNTER = (138, 94, 50)


class Canvas:
    def __init__(self):
        self.buf = bytearray(CW * CW * 3)

    def _row(self, y, x0, x1, r, g, b):
        if y < 0 or y >= CW:
            return
        x0 = max(0, x0)
        x1 = min(CW, x1)
        if x1 <= x0:
            return
        i = (y * CW + x0) * 3
        n = x1 - x0
        self.buf[i:i + n * 3] = bytes((r, g, b)) * n

    def rect(self, x0, y0, x1, y1, color):
        x0, y0, x1, y1 = (int(round(v * SS)) for v in (x0, y0, x1, y1))
        r, g, b = color
        for y in range(max(0, y0), min(CW, y1)):
            self._row(y, x0, x1, r, g, b)

    def hline(self, y, x0, x1, color):
        self.rect(x0, y, x1, y + 1, color)

    def vline(self, x, y0, y1, color):
        self.rect(x, y0, x + 1, y1, color)

    def poly(self, pts, color):
        """Scanline fill of a polygon. pts in 1024-space."""
        pts = [(x * SS, y * SS) for (x, y) in pts]
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(CW - 1, int(math.ceil(max(ys))))
        r, g, b = color
        edges = []
        n = len(pts)
        for i in range(n):
            x0, yy0 = pts[i]
            x1, yy1 = pts[(i + 1) % n]
            if yy0 == yy1:
                continue
            edges.append((yy0, yy1, x0, (x1 - x0) / (yy1 - yy0)))
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs = []
            for (ya, yb, xa, slope) in edges:
                if (ya <= yc < yb) or (yb <= yc < ya):
                    xs.append(xa + (yc - ya) * slope)
            if len(xs) < 2:
                continue
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                self._row(y, int(math.ceil(xs[k])), int(math.floor(xs[k + 1])) + 1,
                          r, g, b)

    def ellipse(self, cx, cy, rx, ry, color, rot=0.0, n=48):
        pts = []
        for i in range(n):
            a = 2.0 * math.pi * i / n
            x = rx * math.cos(a)
            y = ry * math.sin(a)
            if rot:
                ca, sa = math.cos(rot), math.sin(rot)
                x, y = x * ca - y * sa, x * sa + y * ca
            pts.append((cx + x, cy + y))
        self.poly(pts, color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def thick_line(self, x0, y0, x1, y1, width, color):
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy)
        if L == 0:
            self.circle(x0, y0, width / 2.0, color)
            return
        nx, ny = -dy / L * width / 2.0, dx / L * width / 2.0
        self.poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                   (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], color)
        self.circle(x0, y0, width / 2.0, color)
        self.circle(x1, y1, width / 2.0, color)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color, steps=24):
        pts = []
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        for i in range(len(pts) - 1):
            self.thick_line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                            width, color)

    def rrect(self, x0, y0, x1, y1, rad, color):
        self.rect(x0 + rad, y0, x1 - rad, y1, color)
        self.rect(x0, y0 + rad, x1, y1 - rad, color)
        self.ellipse(x0 + rad, y0 + rad, rad, rad, color)
        self.ellipse(x1 - rad, y0 + rad, rad, rad, color)
        self.ellipse(x0 + rad, y1 - rad, rad, rad, color)
        self.ellipse(x1 - rad, y1 - rad, rad, rad, color)

    def tube(self, spine, w0, w1, color, steps=24):
        """Smooth tapered tube along a curved spine (Catmull-Rom sampling).

        Drawn as one polygon, so unlike chained thick lines it has no
        bulging joints.
        """
        pts = [spine[0]] + list(spine) + [spine[-1]]
        samples = []
        for i in range(len(spine) - 1):
            p0, p1, p2, p3 = pts[i], pts[i + 1], pts[i + 2], pts[i + 3]
            for j in range(steps):
                t = j / steps
                t2, t3 = t * t, t * t * t
                x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t
                           + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                           + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
                y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t
                           + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                           + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
                samples.append((x, y, t * 0 + (i + t) / (len(spine) - 1)))
        samples.append((spine[-1][0], spine[-1][1], 1.0))
        left, right = [], []
        for k, (x, y, u) in enumerate(samples):
            if k == 0:
                dx, dy = samples[1][0] - x, samples[1][1] - y
            elif k == len(samples) - 1:
                dx, dy = x - samples[k - 1][0], y - samples[k - 1][1]
            else:
                dx, dy = samples[k + 1][0] - samples[k - 1][0], samples[k + 1][1] - samples[k - 1][1]
            L = math.hypot(dx, dy) or 1.0
            w = (w0 + (w1 - w0) * u) / 2.0
            nx, ny = -dy / L * w, dx / L * w
            left.append((x + nx, y + ny))
            right.append((x - nx, y - ny))
        self.poly(left + list(reversed(right)), color)


def outline_ellipse(cv, cx, cy, rx, ry, color, rot=0.0, pad=5):
    cv.ellipse(cx, cy, rx + pad, ry + pad, INK, rot=rot)


def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


# ------------------------------------------------------------------- scene

def draw_cookie(cv, cx, cy, r):
    cv.circle(cx, cy, r + 3, INK)
    cv.circle(cx, cy, r, COOKIE)
    for (dx, dy, cr) in ((-0.4, -0.3, 0.22), (0.35, -0.35, 0.2),
                         (0.1, 0.25, 0.24), (-0.45, 0.35, 0.18),
                         (0.45, 0.3, 0.16)):
        cv.circle(cx + dx * r, cy + dy * r, cr * r, COOKIE_CHIP)


def draw_background(cv):
    # Wall with a gentle vertical gradient (banded, then downsampled smooth).
    bands = 64
    for i in range(bands):
        t = i / (bands - 1)
        cv.rect(0, 640.0 * i / bands, 1024, 640.0 * (i + 1) / bands,
                lerp(WALL_TOP, WALL_BOT, t))
    # Window, top left.
    cv.rrect(56, 56, 336, 336, 18, INK)
    cv.rrect(66, 66, 326, 326, 12, FRAME)
    cv.rect(76, 76, 316, 316, SKY)
    cv.circle(268, 122, 30, SUN)
    cv.ellipse(140, 140, 42, 18, CLOUD)
    cv.ellipse(180, 152, 34, 14, CLOUD)
    cv.ellipse(240, 220, 46, 18, CLOUD)
    cv.vline(196, 76, 316, FRAME)
    cv.hline(196, 76, 316, FRAME)
    cv.rect(46, 336, 346, 352, FRAME)
    # Framed paw-print picture, top right.
    cv.rrect(700, 84, 836, 220, 10, INK)
    cv.rrect(708, 92, 828, 212, 6, FRAME)
    cv.ellipse(768, 172, 26, 20, DOG_DARK)
    for (dx, dy, rr) in ((-32, -26, 10), (-11, -36, 10), (11, -36, 10),
                         (32, -26, 10)):
        cv.circle(768 + dx, 152 + dy, rr, DOG_DARK)
    # Floor.
    cv.rect(0, 880, 1024, 1024, FLOOR)
    cv.hline(920, 0, 1024, FLOOR_LINE)
    cv.hline(972, 0, 1024, FLOOR_LINE)
    # Counter.
    cv.rect(0, 640, 1024, 692, COUNTER_TOP)
    cv.hline(640, 0, 1024, (214, 158, 96))
    cv.rect(0, 692, 1024, 880, COUNTER_FRONT)
    cv.rect(0, 856, 1024, 880, COUNTER_EDGE)
    for x in (256, 512, 768):
        cv.vline(x, 692, 856, (132, 90, 48))
    # Cabinet doors + knobs on the counter front.
    for (x0, x1) in ((40, 220), (300, 480), (556, 736), (812, 984)):
        cv.rrect(x0, 716, x1, 832, 8, (132, 90, 48))
        cv.rrect(x0 + 8, 724, x1 - 8, 824, 6, COUNTER_FRONT)
        cv.circle((x0 + x1) // 2, 770, 7, (214, 158, 96))


def draw_dog(cv):
    # Floor shadow.
    cv.ellipse(300, 892, 210, 26, SHADOW_FLOOR)
    # Wagging tail: one smooth tapered curve, clearly attached to the rear,
    # with two short motion arcs on its left side.
    cv.tube([(205, 695), (150, 650), (105, 590), (95, 520)], 44, 26, INK)
    cv.tube([(205, 695), (150, 650), (105, 590), (95, 520)], 34, 18, DOG)
    cv.arc(66, 556, 52, 48, math.pi * 1.05, math.pi * 1.7, 7, INK)
    cv.arc(48, 512, 46, 44, math.pi * 1.05, math.pi * 1.7, 7, INK)
    # Hind leg connecting haunch to the foot on the floor.
    cv.thick_line(230, 800, 178, 868, 62, INK)
    cv.thick_line(230, 800, 178, 868, 50, DOG)
    # Hind haunch.
    outline_ellipse(cv, 262, 786, 118, 100, INK, rot=-0.3)
    cv.ellipse(262, 786, 118, 100, DOG, rot=-0.3)
    # Body: tall and upright, leaning up to the counter.
    outline_ellipse(cv, 330, 648, 152, 182, INK, rot=-0.28)
    cv.ellipse(330, 648, 152, 182, DOG, rot=-0.28)
    # Cream belly, smaller and higher than before.
    cv.ellipse(348, 700, 104, 118, DOG_CREAM, rot=-0.28)
    # Back foot on the floor.
    cv.ellipse(178, 872, 58, 26, INK)
    cv.ellipse(178, 870, 52, 21, DOG)
    # Neck.
    cv.thick_line(368, 560, 415, 450, 104, INK)
    cv.thick_line(368, 560, 415, 450, 90, DOG)
    # Collar + blank tag.
    cv.thick_line(378, 540, 452, 498, 26, COLLAR)
    cv.circle(436, 536, 20, INK)
    cv.circle(436, 536, 15, TAG)
    # Big floppy ears drooping alongside the head, sticking out past it.
    cv.poly([(322, 290), (258, 360), (252, 480), (300, 500), (332, 400),
             (340, 310)], DOG_DARK)
    cv.poly([(542, 290), (606, 360), (612, 480), (564, 500), (532, 400),
             (524, 310)], DOG_DARK)
    # Head.
    outline_ellipse(cv, 432, 378, 152, 132, INK)
    cv.ellipse(432, 378, 152, 132, DOG)
    # Muzzle.
    cv.ellipse(432, 442, 98, 62, DOG_CREAM)
    # Nose.
    cv.ellipse(432, 398, 36, 25, NOSE)
    cv.ellipse(432, 392, 14, 8, (110, 80, 60))
    # Happy closed eyes (arches) + raised brows.
    cv.arc(366, 366, 30, 26, math.pi * 1.08, math.pi * 1.92, 11, INK)
    cv.arc(498, 366, 30, 26, math.pi * 1.08, math.pi * 1.92, 11, INK)
    cv.arc(366, 322, 26, 18, math.pi * 1.15, math.pi * 1.85, 7, DOG_DARK)
    cv.arc(498, 322, 26, 18, math.pi * 1.15, math.pi * 1.85, 7, DOG_DARK)
    # Blush.
    cv.ellipse(322, 428, 26, 16, BLUSH)
    cv.ellipse(542, 428, 26, 16, BLUSH)
    # Huge open grin + tongue.
    cv.ellipse(432, 478, 72, 44, INK)
    cv.ellipse(432, 478, 66, 38, MOUTH)
    cv.ellipse(432, 496, 42, 28, TONGUE)
    cv.thick_line(432, 488, 432, 512, 5, (198, 90, 100))
    # Front legs reaching up onto the counter, drawn over the chest so the
    # "paws on the counter" pose reads clearly.
    cv.thick_line(396, 588, 486, 646, 60, INK)
    cv.thick_line(396, 588, 486, 646, 48, DOG)
    cv.thick_line(448, 600, 546, 648, 60, INK)
    cv.thick_line(448, 600, 546, 648, 48, DOG_CREAM)
    cv.ellipse(492, 644, 36, 21, INK)
    cv.ellipse(492, 642, 30, 16, DOG)
    cv.ellipse(552, 646, 36, 21, INK)
    cv.ellipse(552, 644, 30, 16, DOG_CREAM)


def draw_raccoon(cv):
    # Shadow on the counter.
    cv.ellipse(730, 646, 120, 14, SHADOW_COUNTER)
    # Striped tail: one smooth curve rising to the right of the body, grey
    # with dark bands across it and a grey tip.
    cv.tube([(788, 625), (845, 590), (868, 530), (858, 465)], 48, 28, INK)
    cv.tube([(788, 625), (845, 590), (868, 530), (858, 465)], 38, 20, RAC)
    cv.ellipse(864, 540, 26, 15, RAC_DARK, rot=-0.5)
    cv.ellipse(858, 478, 20, 12, RAC_DARK, rot=-0.2)
    # Body.
    outline_ellipse(cv, 722, 566, 72, 88, INK)
    cv.ellipse(722, 566, 72, 88, RAC)
    cv.ellipse(722, 584, 48, 62, RAC_CREAM)
    # Feet.
    cv.ellipse(688, 640, 26, 12, INK)
    cv.ellipse(688, 638, 21, 9, RAC_DARK)
    cv.ellipse(756, 640, 26, 12, INK)
    cv.ellipse(756, 638, 21, 9, RAC_DARK)
    # Ears.
    cv.poly([(668, 400), (660, 356), (694, 380)], INK)
    cv.poly([(672, 396), (666, 368), (686, 382)], (244, 170, 170))
    cv.poly([(764, 398), (776, 354), (788, 396)], INK)
    cv.poly([(770, 392), (776, 366), (784, 390)], (244, 170, 170))
    # Head.
    outline_ellipse(cv, 724, 442, 64, 60, INK)
    cv.ellipse(724, 442, 64, 60, RAC)
    # Black mask across the eyes.
    cv.poly([(664, 424), (786, 424), (780, 458), (670, 458)], RAC_DARK)
    cv.ellipse(664, 441, 10, 17, RAC_DARK)
    cv.ellipse(786, 441, 10, 17, RAC_DARK)
    # Smug half-lidded eyes: white with lid covering the top, pupils aside.
    cv.ellipse(694, 442, 15, 13, (255, 255, 255))
    cv.ellipse(754, 442, 15, 13, (255, 255, 255))
    cv.ellipse(694, 434, 15, 9, RAC_DARK)
    cv.ellipse(754, 434, 15, 9, RAC_DARK)
    cv.circle(698, 446, 6, (20, 20, 20))
    cv.circle(758, 446, 6, (20, 20, 20))
    # Snout + nose.
    cv.ellipse(724, 472, 26, 16, RAC_CREAM)
    cv.ellipse(724, 466, 12, 8, NOSE)
    # Stuffed cheeks: two big bulging cheek pouches.
    cv.circle(676, 496, 32, INK)
    cv.circle(676, 496, 27, RAC_CREAM)
    cv.circle(772, 496, 32, INK)
    cv.circle(772, 496, 27, RAC_CREAM)
    # Arms reaching up, holding a cookie to the mouth.
    cv.thick_line(686, 540, 706, 500, 22, INK)
    cv.thick_line(686, 540, 706, 500, 15, RAC)
    cv.thick_line(758, 540, 738, 500, 22, INK)
    cv.thick_line(758, 540, 738, 500, 15, RAC)
    draw_cookie(cv, 722, 496, 22)
    # Crumbs flying.
    for (x, y, r) in ((660, 470, 4), (788, 468, 4), (800, 500, 3), (648, 505, 3)):
        cv.circle(x, y, r, COOKIE_CHIP)


def draw_snacks(cv):
    # Tipped-over cookie jar lying on its side, mouth facing left toward the
    # raccoon, with a dark open mouth and cookies spilling out of it.
    cv.ellipse(924, 614, 104, 16, SHADOW_COUNTER)
    # Jar body: glass cylinder on its side.
    cv.poly([(880, 572), (880, 650), (968, 650), (968, 572)], JAR_EDGE)
    cv.poly([(886, 578), (886, 644), (962, 644), (962, 578)], JAR)
    cv.rect(894, 588, 908, 636, (255, 255, 255))
    cv.rect(942, 588, 954, 636, (255, 255, 255))
    # Open mouth (dark ellipse) on the left end + rim.
    cv.ellipse(882, 611, 14, 42, JAR_EDGE)
    cv.ellipse(882, 611, 10, 34, (70, 60, 50))
    # Lid knocked off, leaning against the jar's right end.
    cv.ellipse(984, 644, 26, 11, INK)
    cv.ellipse(984, 642, 21, 8, LID)
    cv.ellipse(984, 638, 21, 8, (232, 184, 94))
    # Cookies spilling from the jar mouth toward the raccoon.
    draw_cookie(cv, 848, 600, 20)
    draw_cookie(cv, 822, 632, 18)
    draw_cookie(cv, 864, 644, 17)
    # Cookies scattered on the counter.
    draw_cookie(cv, 606, 660, 22)
    draw_cookie(cv, 664, 666, 19)
    # One cookie tossed through the air from the dog's paw to the raccoon:
    # the dog is handing the loot over.
    draw_cookie(cv, 648, 576, 18)
    cv.thick_line(596, 606, 616, 594, 5, INK)
    cv.thick_line(600, 622, 622, 614, 5, INK)


def render():
    cv = Canvas()
    draw_background(cv)
    draw_dog(cv)
    draw_raccoon(cv)
    draw_snacks(cv)
    return cv


# ------------------------------------------------------------------- PNG out

def png_encode(cv):
    """Downsample 2x2 box average and encode a deterministic PNG."""
    out = bytearray(W * W * 3)
    buf = cv.buf
    for y in range(W):
        r0 = (2 * y) * CW * 3
        r1 = (2 * y + 1) * CW * 3
        o = y * W * 3
        for x in range(W):
            i0 = r0 + x * 6
            i1 = r1 + x * 6
            out[o + x * 3] = (buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3] + 2) // 4
            out[o + x * 3 + 1] = (buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1] + buf[i1 + 4] + 2) // 4
            out[o + x * 3 + 2] = (buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2] + buf[i1 + 5] + 2) // 4
    raw = bytearray()
    stride = W * 3
    for y in range(W):
        raw.append(0)
        raw += out[y * stride:(y + 1) * stride]
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", comp) + chunk(b"IEND", b""))


def main():
    data = png_encode(render())
    try:
        os.makedirs("/output", exist_ok=True)
        path = "/output/entry.png"
        with open(path, "wb") as f:
            f.write(data)
    except OSError:
        path = "entry.png"
        with open(path, "wb") as f:
            f.write(data)
    print("wrote %s (%d bytes)" % (path, len(data)))


if __name__ == "__main__":
    main()
