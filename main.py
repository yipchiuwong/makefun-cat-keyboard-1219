#!/usr/bin/env python3
"""Deny Everything: The Cat on the Keyboard.

Pure-standard-library picture-book renderer. Draws one 1024x1024 frame
(2x supersampled, then downsampled) and writes it as a PNG to
/output/entry.png (or argv[1] when given, for local previews).

The gag: a fat cream-orange cat caught sitting on a glowing keyboard
at night, one paw still planted on the lit ENTER key, the other
raised in protest, huge watery innocent eyes denying everything --
while the monitor shows the gibberish email it just sent TO: BOSS,
already answered with "???".
"""
import math
import struct
import sys
import zlib

SS = 2
W = H = 1024
CW, CH = W * SS, H * SS
buf = bytearray(CW * CH * 3)

INK = (43, 26, 46)


def _span(y, x0, x1, col):
    if y < 0 or y >= CH:
        return
    x0 = max(0, int(x0))
    x1 = min(CW - 1, int(x1))
    if x1 < x0:
        return
    i = (y * CW + x0) * 3
    buf[i:i + (x1 - x0 + 1) * 3] = bytes(col) * (x1 - x0 + 1)


def _span_alpha(y, x0, x1, col, a):
    if y < 0 or y >= CH:
        return
    x0 = max(0, int(x0))
    x1 = min(CW - 1, int(x1))
    ia = 1.0 - a
    r, g, b = col
    base = y * CW * 3
    for x in range(x0, x1 + 1):
        i = base + x * 3
        buf[i] = int(buf[i] * ia + r * a)
        buf[i + 1] = int(buf[i + 1] * ia + g * a)
        buf[i + 2] = int(buf[i + 2] * ia + b * a)


def ellipse(cx, cy, rx, ry, col, alpha=1.0):
    cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
    y0, y1 = int(cy - ry), int(cy + ry)
    for y in range(y0, y1 + 1):
        t = (y - cy) / ry
        if abs(t) > 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        if alpha >= 1.0:
            _span(y, cx - dx, cx + dx, col)
        else:
            _span_alpha(y, cx - dx, cx + dx, col, alpha)


def rrect(x, y, w, h, r, col):
    x, y, w, h, r = x * SS, y * SS, w * SS, h * SS, r * SS
    for yy in range(int(y), int(y + h) + 1):
        dy = min(yy - y, y + h - yy)
        if dy >= r:
            _span(yy, x, x + w, col)
        else:
            dx = r - math.sqrt(max(0.0, r * r - (r - dy) ** 2))
            _span(yy, x + dx, x + w - dx, col)


def poly(pts, col):
    p = [(x * SS, y * SS) for x, y in pts]
    ys = [q[1] for q in p]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        n = len(p)
        for i in range(n):
            x1, y1 = p[i]
            x2, y2 = p[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            _span(y, xs[i], xs[i + 1], col)


def capsule(p1, p2, w, col):
    x1, y1 = p1[0] * SS, p1[1] * SS
    x2, y2 = p2[0] * SS, p2[1] * SS
    r = w * SS / 2
    vx, vy = x2 - x1, y2 - y1
    ln2 = vx * vx + vy * vy or 1.0
    for y in range(int(min(y1, y2) - r), int(max(y1, y2) + r) + 1):
        if y < 0 or y >= CH:
            continue
        for x in range(int(min(x1, x2) - r), int(max(x1, x2) + r) + 1):
            if x < 0 or x >= CW:
                continue
            t = max(0.0, min(1.0, ((x - x1) * vx + (y - y1) * vy) / ln2))
            dx = x - (x1 + t * vx)
            dy = y - (y1 + t * vy)
            if dx * dx + dy * dy <= r * r:
                i = (y * CW + x) * 3
                buf[i], buf[i + 1], buf[i + 2] = col


def polyline(pts, w, col):
    for a, b in zip(pts, pts[1:]):
        capsule(a, b, w, col)


def arc_pts(cx, cy, rx, ry, a0, a1, n=24):
    return [(cx + rx * math.cos(a0 + (a1 - a0) * i / n),
             cy + ry * math.sin(a0 + (a1 - a0) * i / n)) for i in range(n + 1)]


def lerp(c1, c2, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


# ---------------------------------------------------------------- font
def _circ(cx, cy, rx, ry, a0=0.0, a1=2 * math.pi):
    return arc_pts(cx, cy, rx, ry, a0, a1, 20)


GLYPH = {
    'A': [[(0, 1), (.5, 0), (1, 1)], [(.22, .62), (.78, .62)]],
    'S': [[(.85, .16), (.55, .02), (.2, .12), (.15, .36), (.5, .5),
           (.85, .62), (.8, .88), (.45, 1), (.12, .88)]],
    'D': [[(.12, 0), (.12, 1)], [(.12, 0), (.55, .05), (.9, .35),
                                 (.9, .65), (.55, .95), (.12, 1)]],
    'F': [[(.85, 0), (.15, 0), (.15, 1)], [(.15, .48), (.7, .48)]],
    'G': [[(.9, .22), (.6, .02), (.25, .1), (.08, .4), (.12, .75),
           (.4, .98), (.8, .95), (.92, .7), (.92, .55), (.55, .55)]],
    'H': [[(.12, 0), (.12, 1)], [(.88, 0), (.88, 1)],
          [(.12, .5), (.88, .5)]],
    'J': [[(.45, 0), (.95, 0)], [(.82, 0), (.82, .72), (.58, .97),
                                 (.25, .95), (.08, .76)]],
    'K': [[(.15, 0), (.15, 1)], [(.85, 0), (.2, .48)],
          [(.34, .38), (.9, 1)]],
    'L': [[(.18, 0), (.18, 1), (.9, 1)]],
    'T': [[(.05, 0), (.95, 0)], [(.5, 0), (.5, 1)]],
    'O': [_circ(.5, .5, .42, .5)],
    'B': [[(.15, 0), (.15, 1)],
          [(.15, 0), (.6, .03), (.82, .22), (.6, .46), (.15, .48)],
          [(.15, .48), (.68, .52), (.88, .74), (.62, .97), (.15, 1)]],
    'E': [[(.85, 0), (.15, 0), (.15, 1), (.88, 1)],
          [(.15, .5), (.72, .5)]],
    'N': [[(.12, 1), (.12, 0), (.88, 1), (.88, 0)]],
    'R': [[(.15, 0), (.15, 1)],
          [(.15, 0), (.6, .03), (.82, .22), (.6, .46), (.15, .48)],
          [(.5, .48), (.9, 1)]],
    '?': [[(.15, .26), (.4, .03), (.75, .08), (.88, .32), (.7, .52),
           (.5, .62), (.5, .74)]],
    '!': [[(.5, 0), (.5, .66)]],
    ';': [[(.56, .62), (.46, .88), (.3, 1.0)]],
    '8': [_circ(.5, .26, .3, .26), _circ(.5, .74, .36, .27)],
    '9': [_circ(.5, .3, .36, .3), [(.84, .34), (.8, .72), (.55, .97),
                                   (.2, .92)]],
    '\u2713': [[(.05, .55), (.38, .9), (.95, .08)]],
}
DOTS = {':': [(.5, .3), (.5, .74)], ';': [(.5, .32)],
        '!': [(.5, .92)], '?': [(.5, .94)]}


def text(s, x, y, cap, col, weight=None):
    """Chunky rounded stroke text; cap = cap height in px."""
    w = weight or cap * 0.19
    adv = cap * 0.8
    for ch in s:
        if ch != ' ':
            for stroke in GLYPH.get(ch, []):
                pts = [(x + px * cap * 0.66, y + py * cap) for px, py in stroke]
                polyline(pts, w, col)
            for px, py in DOTS.get(ch, []):
                ellipse(x + px * cap * 0.66, y + py * cap,
                        w * 0.62, w * 0.62, col)
        x += adv
    return x


def text_w(s, cap):
    return len(s) * cap * 0.8 - cap * 0.14


# ---------------------------------------------------------------- scene
def draw():
    # night wall gradient + stars
    for y in range(H):
        c = lerp((24, 28, 66), (10, 13, 38), y / H)
        _span(y * SS, 0, CW - 1, c)
        _span(y * SS + 1, 0, CW - 1, c)
    seed = 7
    for _ in range(90):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        sx, sy = seed % 1024, (seed // 1024) % 620
        r = 1.6 + (seed % 3)
        ellipse(sx, sy, r, r, (150, 170, 230), alpha=0.55)

    # screen glow wash on the wall / cat side
    ellipse(330, 280, 430, 340, (70, 190, 230), alpha=0.16)
    ellipse(740, 560, 420, 430, (255, 170, 80), alpha=0.10)

    # ---- monitor
    rrect(30, 46, 596, 512, 30, INK)
    rrect(38, 54, 580, 496, 26, (35, 41, 74))
    for yy in range(80, 488):  # glowing screen gradient
        c = lerp((196, 246, 255), (110, 216, 242), (yy - 80) / 408)
        _span(yy * SS, 64 * SS, 594 * SS, c)
        _span(yy * SS + 1, 64 * SS, 594 * SS, c)
    # mail top bar
    rrect(64, 80, 530, 60, 14, (29, 95, 138))
    rrect(64, 116, 530, 24, 0, (29, 95, 138))
    text("TO: BOSS", 90, 93, 36, (255, 255, 255))
    for i, c in enumerate([(255, 110, 110), (255, 205, 90), (110, 230, 150)]):
        ellipse(512 + i * 34, 110, 10, 10, c)
    # gibberish, huge and clear
    navy = (18, 58, 109)
    text("ASDFGHJKL;;;", 80, 162, 50, navy)
    text("JJJJJKKKK88!", 80, 238, 50, navy)
    text("SDFG;;;;;JJ", 80, 314, 50, navy)
    # SENT pill + boss reply bubble (the twist)
    rrect(84, 404, 210, 56, 28, INK)
    rrect(88, 408, 202, 48, 24, (34, 181, 115))
    text("SENT \u2713", 112, 417, 32, (255, 255, 255))
    poly([(512, 452), (566, 492), (470, 468)], INK)
    ellipse(468, 430, 92, 50, INK)
    ellipse(468, 430, 85, 43, (239, 71, 111))
    text("???", 468 - text_w("???", 42) / 2, 409, 42, (255, 255, 255))
    # stand
    poly([(288, 550), (372, 550), (396, 640), (264, 640)], (35, 41, 74))
    ellipse(330, 646, 130, 20, (28, 33, 62))

    # ---- desk
    for y in range(748, H):
        c = lerp((82, 48, 64), (46, 30, 44), (y - 748) / (H - 748))
        _span(y * SS, 0, CW - 1, c)
        _span(y * SS + 1, 0, CW - 1, c)
    capsule((0, 750), (1024, 750), 5, (120, 76, 92))

    # ---- keyboard in perspective
    poly([(64, 640), (700, 640), (806, 990), (0, 990)], INK)
    poly([(72, 648), (692, 648), (794, 982), (10, 982)], (46, 42, 74))
    rows = [(664, 706, 96, 668), (716, 762, 74, 690),
            (772, 824, 50, 714), (834, 920, 26, 742)]
    for ri, (y0, y1, xl, xr) in enumerate(rows):
        n = 9 if ri < 3 else 6
        kw = (xr - xl) / n
        for ki in range(n):
            kx = xl + ki * kw
            c = (86, 80, 138) if (ki + ri) % 3 else (66, 60, 112)
            rrect(kx + 4, y0, kw - 8, y1 - y0, 9, c)
            rrect(kx + 9, y0 + 5, kw - 18, 8, 4, (128, 120, 180))
    # glowing ENTER key; label peeks out left of the planted paw
    ellipse(486, 806, 150, 68, (255, 176, 32), alpha=0.35)
    ellipse(486, 806, 112, 50, (255, 196, 64), alpha=0.45)
    rrect(374, 768, 212, 70, 13, INK)
    rrect(380, 774, 200, 58, 10, (255, 176, 32))
    text("ENTER", 388, 792, 22, (90, 48, 8))

    # ---- tail curling along the desk
    tail = [(930, 862), (880, 930), (760, 962), (660, 950), (612, 902)]
    polyline(tail, 68, INK)
    polyline(tail, 54, (246, 169, 76))
    for p in [(852, 918), (762, 946), (682, 938)]:
        capsule((p[0] - 6, p[1] - 24), (p[0] + 8, p[1] + 22), 15,
                (214, 116, 44))

    # ---- body (sitting on the keyboard's right half)
    ellipse(745, 712, 246, 258, INK)
    ellipse(745, 712, 238, 250, (246, 169, 76))
    ellipse(718, 772, 148, 162, (255, 227, 194))
    for a0 in (2.55, 2.85, 3.15):  # flank stripes
        polyline(arc_pts(745, 712, 222, 234, a0, a0 + 0.34, 10), 17,
                 (214, 116, 44))
    # cyan screen rim-light down the body's left edge
    polyline(arc_pts(745, 712, 232, 244, 2.62, 3.32, 26), 11,
             (127, 231, 255))
    # front key row in front of the belly: the cat sits ON the keyboard
    for ki in range(7):
        kx = 36 + ki * 138
        rrect(kx, 930, 126, 58, 10, INK)
        rrect(kx + 5, 935, 116, 48, 8, (66, 60, 112) if ki % 2 else (86, 80, 138))
        rrect(kx + 14, 941, 98, 9, 4, (128, 120, 180))
    # feet
    for fx in (612, 862):
        ellipse(fx, 950, 74, 40, INK)
        ellipse(fx, 948, 66, 34, (255, 227, 194))
        for dx in (-26, 0, 26):
            capsule((fx + dx, 928), (fx + dx, 946), 6, (214, 150, 100))

    # ---- ears (right one folded back, guilty)
    poly([(598, 312), (566, 138), (706, 214)], INK)
    poly([(606, 300), (582, 162), (692, 222)], (246, 169, 76))
    poly([(612, 282), (598, 196), (668, 232)], (255, 158, 178))
    poly([(834, 230), (976, 268), (902, 344)], INK)
    poly([(840, 242), (952, 272), (898, 330)], (246, 169, 76))
    poly([(854, 256), (920, 276), (892, 314)], (255, 158, 178))

    # ---- head
    ellipse(735, 398, 189, 189, INK)
    ellipse(735, 398, 181, 181, (249, 180, 92))
    polyline(arc_pts(735, 398, 176, 176, 2.35, 3.5, 26), 11,
             (127, 231, 255))  # screen rim-light
    for dx in (-52, 0, 52):  # forehead stripes
        capsule((735 + dx, 232), (735 + dx, 272), 16, (214, 116, 44))
    ellipse(735, 478, 108, 74, (255, 236, 210))  # muzzle
    ellipse(598, 472, 34, 20, (255, 140, 165), alpha=0.65)  # blush
    ellipse(872, 472, 34, 20, (255, 140, 165), alpha=0.65)

    # innocent 八字 brows (inner ends raised)
    capsule((592, 330), (678, 300), 15, INK)
    capsule((878, 330), (792, 300), 15, INK)

    # huge watery emerald eyes, screen reflected in the pupils
    for ex in (652, 818):
        ellipse(ex, 402, 44, 58, INK)
        ellipse(ex, 402, 39, 53, (255, 255, 255))
        ellipse(ex, 406, 33, 46, (18, 160, 110))
        ellipse(ex, 408, 20, 34, (16, 24, 28))
        rrect(ex - 15, 382, 17, 13, 3, (140, 235, 255))
        ellipse(ex + 12, 430, 8, 8, (255, 255, 255))
        ellipse(ex - 16, 442, 4.5, 4.5, (255, 255, 255))

    # nose + tiny "o" mouth
    poly([(716, 452), (754, 452), (735, 474)], (240, 110, 140))
    ellipse(735, 500, 15, 19, INK)
    ellipse(735, 503, 9, 12, (140, 60, 70))
    # whiskers
    for sgn in (-1, 1):
        for dy, ln in ((-16, 96), (2, 108), (20, 92)):
            capsule((735 + sgn * 62, 478 + dy // 2),
                    (735 + sgn * (62 + ln), 478 + dy), 5, (255, 240, 220))

    # guilty sweat drop
    poly([(922, 268), (898, 322), (946, 322)], INK)
    ellipse(922, 326, 25, 25, INK)
    poly([(922, 278), (904, 320), (940, 320)], (140, 225, 255))
    ellipse(922, 324, 18, 18, (140, 225, 255))
    ellipse(914, 316, 6, 9, (255, 255, 255))

    # ---- raised right paw, pink pads up: "wasn't me"
    capsule((884, 676), (878, 596), 80, INK)
    capsule((884, 676), (878, 596), 66, (246, 169, 76))
    ellipse(878, 556, 58, 66, INK)
    ellipse(878, 556, 51, 59, (255, 236, 210))
    ellipse(878, 578, 25, 20, (255, 140, 165))
    for dx, dy in ((-30, -34), (0, -44), (30, -34)):
        ellipse(878 + dx, 556 + dy, 12, 15, (255, 140, 165))

    # ---- left paw planted on ENTER, still pressing
    capsule((630, 694), (552, 788), 84, INK)
    capsule((630, 694), (552, 788), 70, (246, 169, 76))
    ellipse(528, 802, 62, 46, INK)
    ellipse(528, 800, 55, 40, (255, 236, 210))
    for dx in (-30, 0, 30):
        capsule((528 + dx, 772), (528 + dx, 792), 6, (214, 150, 100))
    ellipse(528, 840, 66, 16, (255, 196, 64), alpha=0.5)  # key glow spill


def write_png(path):
    out = bytearray()
    for y in range(H):
        out.append(0)
        r0 = (2 * y) * CW * 3
        r1 = (2 * y + 1) * CW * 3
        for x in range(W):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            for c in range(3):
                out.append((buf[i0 + c] + buf[i0 + 3 + c] +
                            buf[i1 + c] + buf[i1 + 3 + c]) // 4)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(out), 9)) +
           chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


if __name__ == "__main__":
    draw()
    target = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"
    n = write_png(target)
    print(f"wrote {target}: {W}x{H}, {n} bytes")
