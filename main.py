#!/usr/bin/env python3
"""Snowman on His First Beach Job: The Melting Ice Cream Seller.

Pure standard library. Draws a 1024x1024 scene with a small scanline
rasterizer (2x supersampling for smooth edges) and writes a PNG with a
hand-rolled encoder (zlib + struct). No external assets, no text.
"""

import math
import os
import random
import struct
import sys
import zlib

W = H = 1024
SS = 2  # supersampling factor
CW, CH = W * SS, H * SS


def C(hexstr):
    return (int(hexstr[0:2], 16), int(hexstr[2:4], 16), int(hexstr[4:6], 16))


# Palette
SKY_TOP, SKY_BOT = C("1FA8E0"), C("CDEFFB")
SEA_TOP, SEA_BOT = C("0E8FA8"), C("35C4C9")
SAND_TOP, SAND_BOT = C("FBE3A1"), C("F2C063")
WHITE = C("FFFFFF")
SNOW_SHADE = C("D8EDF8")
SNOW_DEEP = C("A9D4EC")
INK = C("20303F")
RED = C("E63946")
RED_DK = C("B91F30")
CREAM = C("FFF6E5")
ORANGE = C("F5821F")
ORANGE_DK = C("C85E0A")
YELLOW = C("FFC93C")
SUN = C("FFD93B")
SUN_CORE = C("FFE873")
BROWN = C("7A4A21")
BROWN_DK = C("54300F")
PINK = C("FF9FB2")
PINK_DK = C("F2668B")
MINT = C("7FE0C3")
MINT_DK = C("2BA88A")
CHOCO = C("8A5632")
TEAL_DK = C("0B6E82")
GREY = C("B9CBD6")


class Canvas:
    def __init__(self):
        self.rows = [bytearray(CW * 3) for _ in range(CH)]

    def span(self, y, x0, x1, col):
        if y < 0 or y >= CH:
            return
        if x0 < 0:
            x0 = 0
        if x1 >= CW:
            x1 = CW - 1
        if x1 < x0:
            return
        row = self.rows[y]
        row[x0 * 3:(x1 + 1) * 3] = bytes(col) * (x1 - x0 + 1)

    def rect(self, x, y, w, h, col):
        x0, x1 = int(x * SS), int((x + w) * SS) - 1
        for yy in range(int(y * SS), int((y + h) * SS)):
            self.span(yy, x0, x1, col)

    def vgrad(self, y0, y1, top, bot):
        for y in range(int(y0), int(y1)):
            t = (y - y0) / max(1, (y1 - y0 - 1))
            col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            for yy in range(y * SS, (y + 1) * SS):
                self.span(yy, 0, CW - 1, col)

    def ellipse(self, cx, cy, rx, ry, col):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        y0, y1 = int(cy - ry), int(cy + ry)
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self.span(y, int(cx - dx), int(cx + dx), col)

    def circle(self, cx, cy, r, col):
        self.ellipse(cx, cy, r, r, col)

    def polygon(self, pts, col):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(pts)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            xs = []
            for i in range(n):
                x1, y1e = pts[i]
                x2, y2e = pts[(i + 1) % n]
                if (y1e <= yc < y2e) or (y2e <= yc < y1e):
                    xs.append(x1 + (yc - y1e) / (y2e - y1e) * (x2 - x1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(y, int(xs[i]), int(xs[i + 1]), col)

    def line(self, x1, y1, x2, y2, width, col):
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy) or 1
        nx, ny = -dy / length * width / 2, dx / length * width / 2
        self.polygon([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                      (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], col)
        self.circle(x1, y1, width / 2, col)
        self.circle(x2, y2, width / 2, col)

    def polyline(self, pts, width, col):
        for a, b in zip(pts, pts[1:]):
            self.line(a[0], a[1], b[0], b[1], width, col)

    def arc(self, cx, cy, rx, ry, a0, a1, width, col, steps=40):
        pts = []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.polyline(pts, width, col)

    def rrect(self, x, y, w, h, r, col):
        self.rect(x + r, y, w - 2 * r, h, col)
        self.rect(x, y + r, w, h - 2 * r, col)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, col)

    def rot_ellipse(self, cx, cy, rx, ry, deg, col):
        a = math.radians(deg)
        pts = []
        for i in range(48):
            t = 2 * math.pi * i / 48
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * math.cos(a) - ey * math.sin(a),
                        cy + ex * math.sin(a) + ey * math.cos(a)))
        self.polygon(pts, col)


def lerp_col(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def draw_cone(cv, cx, cy, scale, scoop, drip=True):
    """Ice-cream cone: scoop top-centre at (cx, cy)."""
    s = scale
    # cone
    cv.polygon([(cx - 34 * s, cy + 26 * s), (cx + 34 * s, cy + 26 * s),
                (cx, cy + 118 * s)], C("E0A458"))
    cv.polygon([(cx - 34 * s, cy + 26 * s), (cx, cy + 118 * s),
                (cx - 6 * s, cy + 26 * s)], C("C9853C"))
    for i in range(-2, 3):
        cv.line(cx + i * 13 * s, cy + 32 * s, cx + i * 4 * s, cy + 92 * s,
                3.5 * s, C("B8742E"))
    # scoop with melting skirt
    cv.circle(cx, cy, 42 * s, scoop)
    cv.ellipse(cx, cy + 30 * s, 40 * s, 16 * s, scoop)
    for dx, ln in ((-30, 26), (-8, 40), (16, 30), (32, 20)):
        cv.ellipse(cx + dx * s, cy + (30 + ln / 2) * s, 8 * s, ln / 2 * s, scoop)
    cv.ellipse(cx - 14 * s, cy - 16 * s, 16 * s, 10 * s,
               lerp_col(scoop, WHITE, 0.45))
    if drip:
        cv.ellipse(cx + 20 * s, cy + 86 * s, 6 * s, 10 * s, scoop)
    # cherry
    cv.circle(cx + 6 * s, cy - 44 * s, 11 * s, RED)
    cv.circle(cx + 2 * s, cy - 48 * s, 4 * s, C("FFB3BC"))
    cv.arc(cx + 6 * s, cy - 58 * s, 10 * s, 10 * s, -160, -40, 3.5 * s, BROWN_DK, 12)


def draw_sweat(cv, cx, cy, s, tilt=0):
    cv.circle(cx, cy + 10 * s, 13 * s, C("4FC3F7"))
    cv.polygon([(cx - 11 * s, cy + 6 * s), (cx + 11 * s, cy + 6 * s),
                (cx + tilt * s, cy - 24 * s)], C("4FC3F7"))
    cv.circle(cx - 4 * s, cy + 6 * s, 4 * s, C("D6F2FF"))


def scene():
    cv = Canvas()
    rng = random.Random(7)

    # ---- sky, sea, sand ----
    cv.vgrad(0, 545, SKY_TOP, SKY_BOT)
    cv.vgrad(520, 690, SEA_TOP, SEA_BOT)
    cv.vgrad(672, 1024, SAND_TOP, SAND_BOT)
    # foam edge where sea meets sand
    for x in range(-40, 1060, 90):
        cv.ellipse(x + 45, 676, 62, 13, WHITE)
    cv.ellipse(512, 690, 560, 12, C("FFF3D6"))
    # sea sparkles + wavelets
    for _ in range(46):
        x, y = rng.uniform(10, 1010), rng.uniform(545, 655)
        w = rng.uniform(14, 42)
        cv.line(x, y, x + w, y, 4, C("BDEFF2"))
    for x, y in ((120, 585), (860, 600), (620, 560), (300, 625)):
        cv.arc(x, y, 46, 13, 15, 165, 6, WHITE, 24)

    # ---- blazing sun with sunglasses, top right ----
    sx, sy = 882, 138
    for i in range(12):
        a = math.radians(i * 30 + 8)
        long = 168 if i % 2 == 0 else 138
        tip = (sx + long * math.cos(a), sy + long * math.sin(a))
        pa = a + math.pi / 2
        b1 = (sx + 78 * math.cos(a) + 17 * math.cos(pa),
              sy + 78 * math.sin(a) + 17 * math.sin(pa))
        b2 = (sx + 78 * math.cos(a) - 17 * math.cos(pa),
              sy + 78 * math.sin(a) - 17 * math.sin(pa))
        cv.polygon([b1, tip, b2], YELLOW)
    cv.circle(sx, sy, 92, SUN)
    cv.circle(sx, sy, 76, SUN_CORE)
    cv.rrect(sx - 62, sy - 30, 52, 40, 16, INK)   # sunglasses
    cv.rrect(sx + 10, sy - 30, 52, 40, 16, INK)
    cv.line(sx - 10, sy - 16, sx + 10, sy - 16, 8, INK)
    cv.line(sx - 62, sy - 20, sx - 84, sy - 30, 7, INK)
    cv.line(sx + 62, sy - 20, sx + 84, sy - 30, 7, INK)
    cv.line(sx - 48, sy - 22, sx - 28, sy + 2, 7, C("5B7A8C"))
    cv.line(sx + 24, sy - 22, sx + 44, sy + 2, 7, C("5B7A8C"))
    cv.arc(sx, sy + 18, 34, 26, 25, 155, 8, ORANGE_DK, 24)  # smug grin
    cv.ellipse(sx - 52, sy + 22, 13, 9, C("FFB25E"))
    cv.ellipse(sx + 52, sy + 22, 13, 9, C("FFB25E"))

    # ---- clouds + seagulls ----
    for cx, cy, s in ((150, 105, 1.0), (560, 70, 0.7), (700, 215, 0.55)):
        for dx, dy, r in ((-55, 8, 34), (0, -12, 46), (55, 8, 36), (0, 14, 40)):
            cv.circle(cx + dx * s, cy + dy * s, r * s, WHITE)
        cv.ellipse(cx, cy + 22 * s, 78 * s, 20 * s, C("E8F6FD"))
    for gx, gy, s in ((255, 150, 1.0), (668, 292, 0.7), (86, 348, 0.8)):
        cv.arc(gx - 20 * s, gy, 22 * s, 13 * s, 200, 345, 5.5 * s, INK, 16)
        cv.arc(gx + 20 * s, gy, 22 * s, 13 * s, 195, 340, 5.5 * s, INK, 16)

    # sand speckles
    for _ in range(260):
        x, y = rng.uniform(5, 1019), rng.uniform(700, 1019)
        cv.circle(x, y, rng.uniform(1.6, 3.4), C("E3AC55"))

    # ---- beach umbrella behind the snowman ----
    ux, uy = 398, 258
    cv.line(ux, uy, 318, 800, 13, BROWN)           # pole
    cv.circle(318, 800, 10, BROWN_DK)
    stripes = [RED, CREAM]
    seg = 9
    for i in range(seg):
        a0 = math.radians(180 + 180 * i / seg)
        a1 = math.radians(180 + 180 * (i + 1) / seg)
        pts = [(ux, uy)]
        for k in range(9):
            a = a0 + (a1 - a0) * k / 8
            pts.append((ux + 330 * math.cos(a), uy + 178 * math.sin(a)))
        cv.polygon(pts, stripes[i % 2])
    # scalloped rim + shading
    for i in range(seg):
        a = math.radians(180 + 180 * (i + 0.5) / seg)
        cv.circle(ux + 316 * math.cos(a), uy + 170 * math.sin(a), 19,
                  stripes[i % 2])
    cv.line(ux, uy - 178, ux, uy - 214, 8, BROWN)
    cv.circle(ux, uy - 222, 13, YELLOW)
    # seagull perched on the umbrella tip
    cv.ellipse(ux + 34, uy - 220, 30, 19, WHITE)
    cv.circle(ux + 60, uy - 236, 15, WHITE)
    cv.polygon([(ux + 72, uy - 238), (ux + 96, uy - 214), (ux + 72, uy - 228)],
               ORANGE)
    cv.circle(ux + 64, uy - 222, 3.6, INK)
    cv.ellipse(ux + 26, uy - 222, 20, 11, GREY)
    cv.polygon([(ux + 6, uy - 226), (ux - 22, uy - 214), (ux + 8, uy - 212)], GREY)
    cv.line(ux + 30, uy - 202, ux + 30, uy - 188, 4, ORANGE)
    cv.line(ux + 42, uy - 202, ux + 42, uy - 188, 4, ORANGE)

    # ---- shadows / melting puddle ----
    cv.ellipse(815, 918, 190, 30, C("E8B45E"))       # cart shadow
    # melting puddle: deep-blue rim so it reads as water against the pale
    # sand and his white base, lighter centre, white glint
    cv.ellipse(408, 914, 282, 54, C("4FA8DC"))
    cv.ellipse(408, 910, 268, 48, C("7CCBF0"))
    cv.ellipse(408, 904, 238, 42, C("B9E7F8"))
    cv.ellipse(322, 896, 84, 13, WHITE)
    for x, y, r in ((150, 928, 26), (655, 930, 30), (560, 946, 20), (235, 950, 18)):
        cv.ellipse(x, y, r, r * 0.38, C("7CCBF0"))
        cv.ellipse(x, y - 2, r - 7, (r - 7) * 0.38, C("B9E7F8"))

    # ---- ice-cream cart (right) ----
    # sign pole + big melting scoop sign
    cv.line(905, 668, 905, 470, 10, BROWN)
    draw_cone(cv, 905, 408, 1.05, PINK_DK)
    # body
    cv.rrect(652, 668, 322, 216, 26, WHITE)
    cv.rrect(652, 668, 322, 216, 26, WHITE)
    for i in range(6):  # pink stripes on the front
        if i % 2 == 0:
            cv.rect(668 + i * 50, 700, 26, 168, C("FFD9E2"))
    cv.rrect(652, 668, 322, 216, 26, WHITE)  # reset, stripes clipped below
    for i in range(6):
        if i % 2 == 0:
            x = 668 + i * 50
            cv.rect(x, 706, 26, 150, C("FFD9E2"))
            cv.circle(x + 13, 856, 13, C("FFD9E2"))
    cv.rrect(636, 640, 354, 40, 18, RED)             # counter top
    cv.rrect(636, 640, 354, 16, 8, C("F2667A"))
    # painted cone emblem on the front
    cv.circle(813, 752, 40, MINT)
    cv.ellipse(813, 782, 38, 14, MINT)
    cv.ellipse(792, 800, 8, 18, MINT)
    cv.polygon([(778, 786), (848, 786), (813, 862)], C("E0A458"))
    cv.circle(820, 716, 11, RED)
    # melting drip off the counter
    cv.ellipse(700, 700, 10, 26, PINK)
    cv.ellipse(700, 740, 7, 10, PINK)
    # wheels + leg
    cv.circle(712, 896, 40, INK)
    cv.circle(712, 896, 17, GREY)
    cv.circle(712, 896, 7, INK)
    cv.circle(918, 896, 40, INK)
    cv.circle(918, 896, 17, GREY)
    cv.circle(918, 896, 7, INK)
    cv.line(652, 760, 606, 760, 12, BROWN_DK)        # push handle
    cv.line(606, 760, 606, 700, 12, BROWN_DK)
    # tubs of flavours on the counter
    for tx, col in ((700, PINK), (772, MINT), (844, CHOCO)):
        cv.rrect(tx - 30, 606, 60, 38, 8, GREY)
        cv.ellipse(tx, 608, 30, 12, col)
        cv.circle(tx - 12, 600, 13, col)
        cv.circle(tx + 12, 600, 13, col)
    cv.ellipse(772, 636, 8, 16, MINT)                # drip from mint tub

    # ---- snowman body ----
    # melting streams down his left side into the puddle
    for x, y0, w in ((238, 700, 17), (262, 760, 13), (575, 730, 14)):
        cv.rrect(x - w, y0, 2 * w, 905 - y0, w, SNOW_SHADE)
        cv.ellipse(x, 905, w + 14, 12, C("C4EEFB"))
    cv.ellipse(452, 700, 178, 218, SNOW_SHADE)       # body shade crescent
    cv.ellipse(408, 682, 182, 222, WHITE)            # body
    cv.ellipse(300, 560, 60, 90, C("F2FAFE"))        # soft highlight
    # sagging melt bulge at the base
    cv.ellipse(408, 862, 196, 58, WHITE)
    cv.ellipse(408, 884, 180, 40, SNOW_SHADE)
    cv.ellipse(408, 872, 180, 40, WHITE)

    # melting drips running down his sides into the puddle: blue-edged so
    # the streams read against both his white body and the sand, with a
    # splash ring + droplets where each stream lands
    for x, y0 in ((242, 716), (574, 736)):
        pts = [(x + 7 * math.sin((y - y0) / 34), y)
               for y in range(y0, 901, 16)]
        cv.polyline(pts, 23, C("93CDEB"))
        cv.polyline(pts, 16, C("CDEFFB"))
        cv.ellipse(x, y0, 14, 22, C("B9E7F8"))
        cv.arc(x, 908, 36, 11, 0, 360, 5, C("4FA8DC"), 36)
        cv.arc(x, 908, 22, 7, 0, 360, 4, WHITE, 28)
        for dx, dy, r in ((-30, -16, 5), (28, -22, 6), (4, -30, 4)):
            cv.circle(x + dx, 908 + dy, r, C("4FC3F7"))
    # ripples spreading across the front of the puddle
    cv.arc(408, 916, 205, 34, 18, 162, 5, C("4FA8DC"), 40)
    cv.arc(408, 916, 148, 25, 18, 162, 4, WHITE, 36)

    # apron (first day on the job!)
    cv.polygon([(322, 596), (494, 596), (522, 838), (294, 838)], MINT)
    cv.polygon([(322, 596), (494, 596), (522, 838), (294, 838)], MINT)
    cv.ellipse(408, 838, 114, 22, MINT)
    cv.polygon([(470, 596), (494, 596), (522, 838), (496, 838)], MINT_DK)
    cv.line(330, 596, 356, 520, 13, MINT_DK)         # straps
    cv.line(486, 596, 460, 520, 13, MINT_DK)
    cv.rrect(356, 724, 104, 78, 14, C("A9EFD8"))     # pocket
    cv.rrect(356, 724, 104, 20, 10, MINT_DK)
    draw_cone(cv, 408, 762, 0.34, PINK, drip=False)  # pocket emblem
    # name badge
    cv.rrect(452, 622, 62, 42, 9, YELLOW)
    cv.circle(470, 643, 10, RED)
    cv.line(488, 634, 504, 634, 6, INK)
    cv.line(488, 650, 500, 650, 6, INK)
    # coal buttons peeking above the apron
    cv.circle(408, 548, 11, INK)

    # bow tie
    cv.polygon([(408, 502), (344, 472), (344, 532)], RED)
    cv.polygon([(408, 502), (472, 472), (472, 532)], RED)
    cv.polygon([(408, 502), (472, 472), (472, 532)], RED_DK)
    cv.polygon([(408, 502), (440, 486), (472, 472), (472, 532), (440, 518)], RED)
    cv.circle(408, 502, 17, RED_DK)

    # arms: left waving hello, right holding up a melting cone
    cv.line(268, 618, 158, 512, 17, BROWN)
    for fx, fy in ((128, 470), (152, 458), (180, 466), (196, 488)):
        cv.line(158, 512, fx, fy, 10, BROWN)
    cv.line(548, 606, 648, 492, 17, BROWN)
    for fx, fy in ((668, 470), (652, 458), (676, 492)):
        cv.line(648, 492, fx, fy, 10, BROWN)
    draw_cone(cv, 656, 392, 1.12, C("FFB3C7"))
    cv.ellipse(648, 500, 12, 18, C("FFB3C7"))        # melt running onto hand
    for fx, fy in ((632, 486), (646, 500), (664, 492)):
        cv.line(648, 492, fx, fy, 9, BROWN)          # fingers gripping cone

    # ---- head ----
    cv.ellipse(438, 372, 128, 124, SNOW_SHADE)       # shade crescent
    cv.ellipse(408, 358, 132, 128, WHITE)
    cv.ellipse(340, 300, 44, 58, C("F2FAFE"))
    # melting drip from chin + falling droplet
    cv.ellipse(492, 462, 15, 34, SNOW_SHADE)
    cv.ellipse(492, 512, 9, 13, C("9ADCF2"))
    cv.ellipse(318, 472, 12, 26, SNOW_SHADE)

    # straw boater, tilted
    cv.rot_ellipse(352, 238, 128, 34, -13, C("F4C95D"))
    cv.rot_ellipse(352, 232, 128, 34, -13, C("FFD97A"))
    cv.polygon([(282, 238), (296, 164), (404, 140), (424, 216)], C("F4C95D"))
    cv.polygon([(282, 238), (296, 164), (404, 140), (424, 216)], C("FFD97A"))
    cv.polygon([(288, 214), (420, 192), (424, 216), (282, 238)], RED)
    cv.ellipse(352, 152, 56, 16, C("FFE29A"))

    # face: brave grin, worried brows, drooping carrot
    cv.ellipse(312, 392, 30, 19, PINK)               # cheeks
    cv.ellipse(498, 386, 27, 17, PINK)
    # mouth: upturned crescent grin (dark shape with its top cut away by
    # snow white) so he reads as cheerfully holding it together, not
    # screaming; two buck teeth hang from the top edge of the smile
    cv.ellipse(386, 418, 60, 42, C("7A2E2E"))
    cv.ellipse(386, 388, 62, 30, WHITE)
    cv.ellipse(386, 448, 30, 13, PINK_DK)            # tongue
    for tx in (352, 389):                            # two brave front teeth
        cv.rrect(tx - 2, 404, 35, 30, 8, C("B9CBD6"))  # outline so they read
        cv.rrect(tx, 406, 31, 26, 7, WHITE)
    cv.arc(386, 418, 60, 42, 8, 172, 7, INK, 32)     # grin outline bottom
    # carrot nose, wilting in the heat but lifted clear of cheek/mouth
    cv.polygon([(404, 338), (424, 384), (548, 424)], ORANGE)
    cv.polygon([(404, 338), (548, 424), (466, 372)], C("FF9A3D"))
    cv.line(452, 360, 460, 380, 6, ORANGE_DK)
    cv.line(492, 382, 498, 400, 6, ORANGE_DK)
    cv.ellipse(412, 361, 11, 21, ORANGE_DK)
    # eyes: white sclera with pupils glancing up-right at the smug sun,
    # selling "pretending not to melt" while he watches the culprit
    for ex in (356, 448):
        cv.ellipse(ex, 330, 21, 27, WHITE)
        cv.ellipse(ex, 330, 21, 27, WHITE)
        cv.arc(ex, 330, 21, 27, 180, 360, 4, SNOW_DEEP, 20)
        cv.ellipse(ex + 7, 321, 12, 17, INK)
        cv.circle(ex + 11, 314, 5, WHITE)
        cv.circle(ex + 3, 328, 3, WHITE)
    cv.arc(356, 292, 30, 16, 195, 330, 8, INK, 20)   # raised worried brows
    cv.arc(452, 290, 30, 16, 210, 345, 8, INK, 20)

    # sweat drops flying off
    draw_sweat(cv, 252, 330, 1.0, -8)
    draw_sweat(cv, 228, 420, 0.8, -10)
    draw_sweat(cv, 566, 300, 0.95, 9)
    draw_sweat(cv, 592, 398, 0.75, 11)
    draw_sweat(cv, 300, 238, 0.7, -6)


    # ---- beach extras ----
    # crab, bottom left
    cx, cy = 118, 952
    for sgn in (-1, 1):
        for i in range(3):
            cv.line(cx + sgn * 34, cy + 8 + i * 4, cx + sgn * (66 + i * 6),
                    cy + 26 + i * 8, 8, RED_DK)
        cv.circle(cx + sgn * 58, cy - 34, 24, RED)
        cv.polygon([(cx + sgn * 58, cy - 34), (cx + sgn * 86, cy - 58),
                    (cx + sgn * 66, cy - 22)], RED)
        cv.line(cx + sgn * 30, cy - 6, cx + sgn * 52, cy - 24, 11, RED)
    cv.ellipse(cx, cy, 48, 32, RED)
    cv.ellipse(cx, cy - 8, 40, 24, C("F2667A"))
    for sgn in (-1, 1):
        cv.line(cx + sgn * 14, cy - 26, cx + sgn * 16, cy - 48, 6, RED_DK)
        cv.circle(cx + sgn * 16, cy - 52, 10, WHITE)
        cv.circle(cx + sgn * 16, cy - 52, 5, INK)
    cv.arc(cx, cy + 2, 16, 11, 20, 160, 5, RED_DK, 16)
    # starfish
    pts = []
    for i in range(10):
        a = math.radians(-90 + i * 36)
        r = 40 if i % 2 == 0 else 17
        pts.append((905 + r * math.cos(a), 978 + r * math.sin(a) * 0.8))
    cv.polygon(pts, ORANGE)
    cv.circle(905, 978, 6, ORANGE_DK)
    # bucket near the puddle
    cv.polygon([(96, 812), (168, 812), (158, 886), (106, 886)], TEAL_DK)
    cv.ellipse(132, 812, 38, 12, C("35C4C9"))
    cv.ellipse(132, 806, 30, 10, SAND_TOP)
    cv.arc(132, 812, 38, 34, 180, 360, 6, YELLOW, 24)

    return cv


def downsample(cv):
    """2x2 box downsample to 1024x1024 rows of RGB bytes."""
    out = []
    for y in range(H):
        r0 = cv.rows[2 * y]
        r1 = cv.rows[2 * y + 1]
        row = bytearray(W * 3)
        for x in range(W):
            i = 6 * x
            j = 3 * x
            row[j] = (r0[i] + r0[i + 3] + r1[i] + r1[i + 3]) >> 2
            row[j + 1] = (r0[i + 1] + r0[i + 4] + r1[i + 1] + r1[i + 4]) >> 2
            row[j + 2] = (r0[i + 2] + r0[i + 5] + r1[i + 2] + r1[i + 5]) >> 2
        out.append(bytes(row))
    return out


def write_png(path, rows):
    raw = b"".join(b"\x00" + r for r in rows)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"
    size = write_png(out, downsample(scene()))
    print(f"wrote {out} ({size} bytes, {W}x{H})")


if __name__ == "__main__":
    main()
