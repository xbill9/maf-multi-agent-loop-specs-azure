"""Draw the article's cover: a train on a loop between two stations, and a switch out to a third."""

import hashlib
import itertools
import math
from pathlib import Path

from PIL import Image, ImageDraw

W, H, S = 1376, 578, 3
PAPER, SURFACE, NAVY, BLUE, ORANGE, GREY, SHADE = "#FBF6EA", "#FFFFFF", "#12355B", "#3E7CB8", "#F2922B", "#C9C9C6", "#ECE4D2"
im = Image.new("RGB", (W * S, H * S), PAPER)
d = ImageDraw.Draw(im)


def p(*xy):
    return [v * S for v in xy]


def line(pts, fill, w):
    d.line([(x * S, y * S) for x, y in pts], fill=fill, width=round(w * S), joint="curve")


def poly(pts, fill, outline=NAVY, w=3):
    d.polygon([(x * S, y * S) for x, y in pts], fill=fill)
    if outline:
        line([*pts, pts[0], pts[1]], outline, w)


def box(x, y, w, h, fill, r=6, o=NAVY, lw=3):
    d.rounded_rectangle(p(x, y, x + w, y + h), r * S, fill=fill, outline=o, width=lw * S)


def disc(x, y, r, fill, o=NAVY, lw=3):
    d.ellipse(p(x - r, y - r, x + r, y + r), fill=fill, outline=o, width=lw * S)


def track(pts):
    dist = 0
    for (x0, y0), (x1, y1) in itertools.pairwise(pts):
        seg = math.hypot(x1 - x0, y1 - y0)
        dist += seg
        if dist >= 17:
            dist = 0
            nx, ny = -(y1 - y0) / seg, (x1 - x0) / seg
            line([(x0 - nx * 17, y0 - ny * 17), (x0 + nx * 17, y0 + ny * 17)], GREY, 6)
    for side in (-9, 9):
        rail = []
        for (x0, y0), (x1, y1) in itertools.pairwise(pts):
            seg = math.hypot(x1 - x0, y1 - y0) or 1
            rail.append((x0 - (y1 - y0) / seg * side, y0 + (x1 - x0) / seg * side))
        line(rail, NAVY, 3.5)


# the pattern sheet the layout is built on
poly([(95, 85), (1240, 85), (1290, 135), (1290, 505), (95, 505)], SHADE, None)
poly([(83, 73), (1230, 73), (1278, 121), (1278, 493), (83, 493)], SURFACE)
for x in range(123, 1270, 40):
    line([(x, 78 if x < 1230 else 124), (x, 488)], "#EEF3F8", 1.5)
for y in range(113, 490, 40):
    line([(88, y), (1273, y)], "#EEF3F8", 1.5)
poly([(1230, 73), (1230, 121), (1278, 121)], SHADE)

CX, CY, RX, RY = 455, 290, 255, 135
ring = [(CX + RX * math.cos(t * math.pi / 360), CY + RY * math.sin(t * math.pi / 360)) for t in range(722)]


def bez(a, b, c, e, n=300):
    return [
        tuple((1 - t) ** 3 * a[i] + 3 * (1 - t) ** 2 * t * b[i] + 3 * (1 - t) * t * t * c[i] + t**3 * e[i] for i in (0, 1))
        for t in (k / n for k in range(n + 1))
    ]


track(bez((CX + 30, CY + RY), (640, CY + RY), (800, 385), (1120, 385)))
track(ring)
# the switch
line([(515, 455), (548, 418)], ORANGE, 8)
disc(515, 455, 12, ORANGE)


def station(x, y, roof):
    box(x - 62, y - 48, 124, 84, PAPER)
    poly([(x - 78, y - 48), (x - 52, y - 86), (x + 52, y - 86), (x + 78, y - 48)], roof)
    box(x - 82, y + 34, 164, 14, GREY, 3)


# researcher: a magnifying glass
station(190, 285, BLUE)
line([(204, 298), (224, 316)], NAVY, 9)
disc(190, 280, 21, SURFACE, NAVY, 5)
# judge: a check mark and a cross on a sign
station(720, 262, ORANGE)
line([(676, 262), (688, 276), (708, 244)], BLUE, 7)
line([(734, 246), (760, 274)], ORANGE, 7)
line([(760, 246), (734, 274)], ORANGE, 7)
# content builder: an open book at the end of the branch
x, y = 1130, 300
box(x - 105, y + 44, 210, 16, GREY, 3)
poly([(x, y + 34), (x - 95, y + 16), (x - 95, y - 92), (x, y - 72)], PAPER)
poly([(x, y + 34), (x + 95, y + 16), (x + 95, y - 92), (x, y - 72)], SURFACE)
for k in range(4):
    line([(x - 80, y - 66 + k * 20), (x - 16, y - 53 + k * 20)], BLUE if k else ORANGE, 5)
    line([(x + 16, y - 53 + k * 20), (x + 80, y - 66 + k * 20)], GREY, 5)
line([(x, y - 72), (x, y + 34)], NAVY, 4)
line([(1120, 367), (1120, 403)], ORANGE, 9)


# the train, on the top of the loop
def car(cx, fill, engine=False):
    cy = CY - RY * math.sqrt(1 - ((cx - CX) / RX) ** 2)
    a = math.atan2((cx - CX) * RY / RX, math.sqrt(RX**2 - (cx - CX) ** 2)) * 0.9

    def q(px, py):
        return cx + px * math.cos(a) - py * math.sin(a), cy + px * math.sin(a) + py * math.cos(a)

    poly([q(-36, -8), q(36, -8), q(36, -46), q(-36, -46)], fill)
    if engine:
        poly([q(-36, -46), q(-4, -46), q(-4, -74), q(-36, -74)], NAVY)
        poly([q(-28, -52), q(-12, -52), q(-12, -66), q(-28, -66)], SURFACE)
        poly([q(14, -46), q(26, -46), q(30, -66), q(10, -66)], ORANGE)
    else:
        poly([q(-24, -46), q(24, -46), q(18, -64), q(-20, -64)], SURFACE)
    for wx in (-20, 20):
        disc(*q(wx, -6), 10, SURFACE, NAVY, 4)


for cx, f, e in ((372, ORANGE, False), (455, BLUE, False), (538, BLUE, True)):
    car(cx, f, e)

out = im.resize((W, H), Image.LANCZOS)
tmp = Path(__file__).parent / "devto-cover.jpg"
out.save(tmp, quality=92)
name = tmp.with_name(f"devto-cover.{hashlib.sha256(tmp.read_bytes()).hexdigest()[:8]}.jpg")
tmp.rename(name)
print(name.name)
