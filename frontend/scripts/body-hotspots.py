"""Place Body Map tap points inside the illustrated figures.

Reads public/body/<sex>-<side>.webp (transparent cut-outs) and writes
src/data/bodyHotspots.json: { "female-front": { "Head": [x, y], ... }, ... }
in the 220x425 SVG viewBox used by BodyFigure.jsx.

- Face/neck points are placed from the measured head (top of head, narrowest
  point of the neck, shoulder line), because the figures have larger heads
  than the old vector silhouette.
- Every other point starts from the old vector position and is then pulled to
  the nearest spot that is at least INSET units inside the figure's outline,
  so no dot can sit outside the body.

Run:  python3 scripts/body-hotspots.py
"""
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "src/components/BodyFigure.jsx").read_text()
VIEW_TOP, FIG_H, CX = 12, 399, 110
INSET = 4.6  # viewBox units a dot centre must stay inside the outline


def regions(name):
    block = SRC.split(f"export const {name} = [")[1].split("];")[0]
    return [(r, float(x), float(y)) for r, x, y in re.findall(r'region: "([^"]+)", cx: ([\d.]+), cy: ([\d.]+)', block)]


def map_y(y, side):
    # same knots as the old placeOnFigure() remap
    knots = [(12, 12), (52, 72 if side == "front" else 66), (87, 90), (411, 411)]
    for (x0, y0), (x1, y1) in zip(knots, knots[1:]):
        if y <= x1:
            return y0 + (y - x0) / (x1 - x0) * (y1 - y0)
    return y


out = {}
for sex in ("female", "male"):
    for side in ("front", "back"):
        key = f"{sex}-{side}"
        im = Image.open(ROOT / f"public/body/{key}.webp")
        alpha = np.array(im.split()[-1]) > 110
        h, w = alpha.shape
        s = FIG_H / h  # viewBox units per pixel
        left = CX - (w * s) / 2

        def to_view(px, py):
            return round(left + px * s, 1), round(VIEW_TOP + py * s, 1)

        def to_px(x, y):
            return (x - left) / s, (y - VIEW_TOP) / s

        # distance (in px) from each inside pixel to the outline
        dist = ndimage.distance_transform_edt(alpha)
        inside = dist >= INSET / s
        iy, ix = np.nonzero(inside)

        # hands and feet are slimmer, so they get a smaller margin
        inside_thin = dist >= 2.4 / s
        ty, tx = np.nonzero(inside_thin)

        def snap(x, y, thin=False):
            px, py = to_px(x, y)
            ci, cj = int(round(py)), int(round(px))
            mask, yy, xx = (inside_thin, ty, tx) if thin else (inside, iy, ix)
            if 0 <= ci < h and 0 <= cj < w and mask[ci, cj]:
                return round(x, 1), round(y, 1)
            k = np.argmin((xx - px) ** 2 + (yy - py) ** 2)
            return to_view(xx[k], yy[k])

        # --- measure the head ------------------------------------------------
        rows = alpha.sum(axis=1)
        top = int(np.argmax(rows > 0))
        upper = slice(top + int(h * 0.05), top + int(h * 0.22))
        neck = upper.start + int(np.argmin(rows[upper]))  # narrowest neck row
        neck_w = rows[neck]
        shoulder = neck + int(np.argmax(rows[neck:] > neck_w * 2.6))
        head_rows = alpha[top:neck]
        head_cols = np.nonzero(head_rows.any(axis=0))[0]
        mid = (head_cols.min() + head_cols.max()) / 2
        half = (head_cols.max() - head_cols.min()) / 2
        span = neck - top

        def at(fy, fx=0.0):  # point in the head box: fy 0=top..1=neck, fx -1..1
            return to_view(mid + fx * half, top + fy * span)

        face = {}
        if side == "front":
            face = {
                "Head": at(0.17),
                "Right Eye": at(0.50, -0.30), "Left Eye": at(0.50, 0.30),
                "Right Ear": at(0.53, -0.80), "Left Ear": at(0.53, 0.80),
                "Nose": at(0.64),
                "Mouth": at(0.75),
                "Chin": at(0.87),
                "Neck": to_view(mid, neck + (shoulder - neck) * 0.15),
                "Throat": to_view(mid, neck + (shoulder - neck) * 0.65),
            }
        else:
            face = {
                "Head": at(0.35),
                "Base of Skull": at(0.80),
                "Neck": to_view(mid, neck + (shoulder - neck) * 0.45),
            }

        points = {}
        for region, x, y in regions("FRONT_REGIONS" if side == "front" else "BACK_REGIONS"):
            if region in face:
                points[region] = list(face[region])
                continue
            # old remap, then pull inside the outline
            if 100 < y < 200 and abs(x - CX) > 35:
                x = CX + (x - CX) * 0.9
            points[region] = list(snap(x, map_y(y, side)))
        # --- hands and feet: space the dots along the limb from its tip -----
        lab, n = ndimage.label(alpha[int(h * 0.40):int(h * 0.66)])
        comps = []
        for i in range(1, n + 1):
            ys, xs = np.nonzero(lab == i)
            comps.append((xs.mean(), ys.max() + int(h * 0.40), xs, ys))
        comps.sort(key=lambda c: c[0])
        hands = {"viewer-left": comps[0], "viewer-right": comps[-1]} if len(comps) >= 2 else {}

        def tip_points(comp, ups):
            _, bottom, xs, ys = comp
            res = []
            for up in ups:  # units above the tip
                row = bottom - up / s
                band = xs[np.abs(ys + int(h * 0.40) - row) < 3]
                cx = band.mean() if len(band) else comp[0]
                res.append(snap(*to_view(cx, row), thin=True))
            return res

        feet_lab, fn = ndimage.label(alpha[int(h * 0.88):])
        feet = []
        for i in range(1, fn + 1):
            ys, xs = np.nonzero(feet_lab == i)
            feet.append((xs.mean(), ys.max() + int(h * 0.88), xs, ys - 0 + 0))
        feet.sort(key=lambda c: c[0])

        def foot_points(comp, ups):
            _, bottom, xs, ys = comp
            res = []
            for up in ups:
                row = bottom - up / s
                band = xs[np.abs(ys + int(h * 0.88) - row) < 3]
                cx = band.mean() if len(band) else comp[0]
                res.append(snap(*to_view(cx, row), thin=True))
            return res

        # Front view: patient's Right is on the viewer's left. Back view: the opposite.
        near, far = ("Right", "Left") if side == "front" else ("Left", "Right")
        for name, comp in zip((near, far), (hands.get("viewer-left"), hands.get("viewer-right"))):
            if comp is None:
                continue
            if side == "front":
                f, hnd, wr = tip_points(comp, (4, 13, 24))
                points[f"{name} Fingers"], points[f"{name} Hand"], points[f"{name} Wrist"] = list(f), list(hnd), list(wr)
            else:
                hnd, wr = tip_points(comp, (8, 20))
                points[f"{name} Hand"], points[f"{name} Wrist"] = list(hnd), list(wr)
        if len(feet) >= 2:
            for name, comp in zip((near, far), (feet[0], feet[-1])):
                if side == "front":
                    t, fo, an = foot_points(comp, (5, 14, 26))
                    points[f"{name} Toes"], points[f"{name} Foot"], points[f"{name} Ankle"] = list(t), list(fo), list(an)
                else:
                    he, an = foot_points(comp, (5, 20))
                    points[f"{name} Heel"], points[f"{name} Ankle"] = list(he), list(an)

        # no two dots closer than this (units)
        names = list(points)
        for a in range(len(names)):
            for b in range(a + 1, len(names)):
                (x1, y1), (x2, y2) = points[names[a]], points[names[b]]
                if (x1 - x2) ** 2 + (y1 - y2) ** 2 < 5.5 ** 2:
                    print(f"  close: {key} {names[a]} / {names[b]}")
        out[key] = points
        print(key, "head", top, "neck", neck, "shoulder", shoulder)

(ROOT / "src/data/bodyHotspots.json").write_text(json.dumps(out, indent=1) + "\n")
print("wrote src/data/bodyHotspots.json")
