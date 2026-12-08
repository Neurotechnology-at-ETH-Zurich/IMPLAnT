"""One-off: vectorise Icons/skull-horizontal.png's black outline into
Icons/skull-horizontal-art.svg (same 421x685 coordinate space, so the
Bregma/Lambda pixel calibration in intraoperative/buttons_gui_surgery.py
still holds). Only near-black pixels are kept -- the baked-in coloured
letters/arrows/labels are dropped; they are redrawn as real vector text
by build_skull_reference_scene. Pure numpy + Pillow (no potrace needed).

    python3 tools/trace_skull_png.py
"""
import os
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "Icons", "skull-horizontal.png")
DST = os.path.join(ROOT, "Icons", "skull-horizontal-art.svg")
UP = 4          # supersampling before contouring (sub-pixel accuracy)
LEVEL = 0.5
EPS = 0.12      # Douglas-Peucker tolerance, original pixels


def field():
    im = np.array(Image.open(SRC).convert("RGBA")).astype(np.float32)
    a = im[..., 3] / 255.0
    d = np.where(im[..., :3].max(2) < 110, a, 0.0).astype(np.float32)
    big = Image.fromarray(d, mode="F").resize(
        (d.shape[1] * UP, d.shape[0] * UP), Image.BICUBIC)
    return np.pad(np.asarray(big), 1)   # pad so contours close


def marching_squares(f, level):
    """Closed contours as lists of (x, y) in field coordinates."""
    h, w = f.shape
    segs = {}   # edge key -> list of neighbour edge keys

    def interp(p, q, fp, fq):
        t = (level - fp) / (fq - fp) if fq != fp else 0.5
        return (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))

    pts = {}
    links = {}

    def add(k1, k2):
        links.setdefault(k1, []).append(k2)
        links.setdefault(k2, []).append(k1)

    for y in range(h - 1):
        for x in range(w - 1):
            v = (f[y, x], f[y, x + 1], f[y + 1, x + 1], f[y + 1, x])
            idx = sum((1 << i) for i, val in enumerate(v) if val >= level)
            if idx in (0, 15):
                continue
            corners = ((x, y), (x + 1, y), (x + 1, y + 1), (x, y + 1))
            # edges: 0 top, 1 right, 2 bottom, 3 left
            ekeys = (("h", x, y), ("v", x + 1, y), ("h", x, y + 1), ("v", x, y))
            ends = ((0, 1), (1, 2), (3, 2), (0, 3))
            for e, (i, j) in enumerate(ends):
                if ekeys[e] not in pts:
                    pts[ekeys[e]] = interp(corners[i], corners[j], v[i], v[j])
            table = {
                1: [(3, 0)], 2: [(0, 1)], 3: [(3, 1)], 4: [(1, 2)],
                6: [(0, 2)], 7: [(3, 2)], 8: [(2, 3)], 9: [(0, 2)],
                11: [(1, 2)], 12: [(1, 3)], 13: [(0, 1)], 14: [(3, 0)],
            }
            if idx == 5:
                pairs = [(3, 0), (1, 2)] if np.mean(v) >= level else [(0, 1), (2, 3)]
            elif idx == 10:
                pairs = [(0, 1), (2, 3)] if np.mean(v) >= level else [(3, 0), (1, 2)]
            else:
                pairs = table[idx]
            for a_, b_ in pairs:
                add(ekeys[a_], ekeys[b_])

    seen, contours = set(), []
    for start in links:
        if start in seen:
            continue
        loop, prev, cur = [], None, start
        while cur not in seen:
            seen.add(cur)
            loop.append(pts[cur])
            nxt = [n for n in links[cur] if n != prev and n not in seen]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
        if len(loop) > 3:
            contours.append(loop)
    return contours


def dp(points, eps):
    pts = np.asarray(points)
    if len(pts) < 3:
        return pts
    keep = np.zeros(len(pts), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        p, q = pts[i], pts[j]
        seg = q - p
        n = np.hypot(*seg)
        rel = pts[i + 1:j] - p
        dist = (np.abs(seg[0] * rel[:, 1] - seg[1] * rel[:, 0]) / n
                if n > 0 else np.hypot(rel[:, 0], rel[:, 1]))
        k = int(np.argmax(dist))
        if dist[k] > eps:
            m = i + 1 + k
            keep[m] = True
            stack += [(i, m), (m, j)]
    return pts[keep]


def main():
    f = field()
    contours = marching_squares(f, LEVEL)
    d = []
    for c in contours:
        # field coords -> original px (undo pad and supersample, pixel centres)
        c = (np.asarray(c) - 1 + 0.5) / UP - 0.5 + 0.5
        c = dp(np.vstack([c, c[:1]]), EPS)[:-1]
        if len(c) < 3:
            continue
        d.append("M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in c) + " Z")
    # The suture is hidden under the orange Bregma arrow/dot for x~188-198
    # (y~417.5) in the source -- bridge it with a stroke-width quad.
    d.append("M186.5,416.6 L198.5,416.3 L198.5,418.1 L186.5,418.4 Z")
    # ... and a second hairline break at x~216-221 (y~413).
    d.append("M215.0,412.7 L221.5,411.9 L221.5,413.6 L215.0,414.5 Z")
    with open(DST, "w") as fh:
        fh.write('<svg xmlns="http://www.w3.org/2000/svg" width="421" height="685" '
                 'viewBox="0 0 421 685"><path fill="#000" fill-rule="evenodd" d="'
                 + " ".join(d) + '"/></svg>')
    print(len(contours), "contours ->", DST)


if __name__ == "__main__":
    main()
