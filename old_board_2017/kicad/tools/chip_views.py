"""Close-up pictures of every chip, transistor, diode and tube on the 2017 board, and of RV1 and
CON1, with the pads outlined and numbered, pin 1 in red. The tubes' pins also give their function
(IN-14: 1 anode, 2 and 13 the commas, 3 to 11 the digits 1 to 9, 12 the digit 0).

Each side is shown as you see it when you look at that side of the board, turned like the scans
(the board upright, the power connector at the top): the side with the part's silkscreen on the
left, the other side on the right. SMD parts only have pads on their own side, so they get one
picture.

The scans are registered to the board to about a millimetre, so each picture is shifted until
the part's pad pattern (every pad at its size and shape) lies best on the bright solder in the
scan. The outlines then sit on the pads.

Two steps, because pcbnew and Pillow live in different Pythons:
    kicad-python old_board_2017/kicad/tools/chip_views.py dump pads.json
    python3 old_board_2017/kicad/tools/chip_views.py render pads.json front.png back.png old_board_2017/connections/chips

front.png and back.png are the scans rectified by trace_scan.py: 20 px/mm in board coordinates
(KiCad x and y minus 100 mm), both seen from the front.
"""
import json
import os
import re
import sys

PX = 20          # px per mm in the rectified scans
IN14 = {"1": "A", "2": ",", "13": ",", "12": "0", **{str(n): str(n - 2) for n in range(3, 12)}}
MARGIN = 3.0     # mm around the pads
SCALE = 3        # enlargement of the crop


def dump(out):
    import pcbnew
    here = os.path.dirname(os.path.abspath(__file__))
    board = pcbnew.LoadBoard(os.path.join(here, "..", "nixie-2017.kicad_pcb"))
    parts = {}
    for f in board.GetFootprints():
        ref = f.GetReference()
        if not (ref.startswith(("U", "Q", "D", "NX")) or ref in ("RV1", "CON1")):
            continue
        pads = []
        for p in f.Pads():
            bb = p.GetBoundingBox()
            round_ = p.GetShape() in (pcbnew.PAD_SHAPE_CIRCLE, pcbnew.PAD_SHAPE_OVAL)
            pads.append([p.GetNumber(), p.GetPosition().x / 1e6 - 100, p.GetPosition().y / 1e6 - 100,
                         bb.GetWidth() / 1e6, bb.GetHeight() / 1e6, "round" if round_ else "rect"])
        parts[ref] = {
            "side": "B" if f.IsFlipped() else "F",
            "smd": all(p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD for p in f.Pads()),
            "value": f.GetValue(),
            "pads": pads,
        }
    json.dump(parts, open(out, "w"), indent=1)
    print("wrote", out, len(parts), "parts")


def fit(gray, part, centre, reach):
    """The shift (mm) within `reach` of `centre` that puts the pad pattern on the most solder.

    The pattern is every pad drawn at its size (the hole of a through-hole pad left out, it scans
    dark), correlated with the scan. A small pull towards `centre` keeps a row of pins from
    sliding one pitch along itself."""
    import numpy as np
    from scipy.signal import fftconvolve
    xs = [p[1] for p in part["pads"]]
    ys = [p[2] for p in part["pads"]]
    tx0, ty0 = int((min(xs) - 1.5) * PX), int((min(ys) - 1.5) * PX)
    tw, th = int((max(xs) - min(xs) + 3) * PX), int((max(ys) - min(ys) + 3) * PX)
    yy, xx = np.mgrid[0:th, 0:tw]
    tpl = np.zeros((th, tw))
    for num, x, y, w, h, shape in part["pads"]:
        cx, cy = x * PX - tx0, y * PX - ty0
        a, b = w * PX / 2, h * PX / 2
        if shape == "round":
            inside = ((xx - cx) / a) ** 2 + ((yy - cy) / b) ** 2 <= 1
        else:
            inside = (abs(xx - cx) <= a) & (abs(yy - cy) <= b)
        if not part["smd"]:
            inside &= ((xx - cx) ** 2 + (yy - cy) ** 2) > (0.35 * PX) ** 2
        tpl[inside] = 1
    tpl -= tpl.mean()
    r = int((reach + abs(centre[0]) + abs(centre[1])) * PX) + 2
    x0, y0 = max(tx0 - r, 0), max(ty0 - r, 0)
    win = gray[y0:ty0 + th + r, x0:tx0 + tw + r]
    win = (win - win.mean()) / (win.std() or 1)
    score = fftconvolve(win, tpl[::-1, ::-1], mode="valid")
    # score[i, j]: the template's top-left corner at window pixel (j, i): a shift of
    # (x0 + j - tx0, y0 + i - ty0) px from where the board file has the pads
    ii, jj = np.mgrid[0:score.shape[0], 0:score.shape[1]]
    sx = (x0 + jj - tx0) / PX
    sy = (y0 + ii - ty0) / PX
    d2 = (sx - centre[0]) ** 2 + (sy - centre[1]) ** 2
    ok = d2 <= reach ** 2
    if not ok.any():
        return centre
    s = np.where(ok, score / (np.abs(score[ok]).max() or 1) - 0.02 * np.sqrt(d2), -np.inf)
    i, j = np.unravel_index(np.argmax(s), s.shape)
    return float(sx[i, j]), float(sy[i, j])


def render(pads_json, front_png, back_png, outdir):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    parts = json.load(open(pads_json))
    scans = {"F": Image.open(front_png).convert("RGB"), "B": Image.open(back_png).convert("RGB")}
    grays = {k: np.asarray(v.convert("L"), dtype=float) for k, v in scans.items()}
    os.makedirs(outdir, exist_ok=True)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 26)
        title_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 30)
        small = ImageFont.truetype("DejaVuSans.ttf", 22)
    except OSError:
        font = title_font = small = ImageFont.load_default()

    def key(r):
        m = re.match(r"([A-Z]+)(\d+)", r)
        return (m.group(1), int(m.group(2)))

    # The scan's own offset from the board file, from the through-hole parts on the front. SMD
    # rows have a 1.27 mm pitch, so a free fit can land a whole pin off: they are only allowed to
    # move less than half a pitch from this.
    tht = [fit(grays["F"], p, (0.0, 0.0), 1.8) for p in parts.values() if not p["smd"]]
    base = (float(np.median([t[0] for t in tht])), float(np.median([t[1] for t in tht])))
    print("scan offset", tuple(round(c, 2) for c in base))

    for ref in sorted(parts, key=key):
        part = parts[ref]
        xs = [p[1] for p in part["pads"]]
        ys = [p[2] for p in part["pads"]]
        x0, x1 = min(xs) - MARGIN, max(xs) + MARGIN
        y0, y1 = min(ys) - MARGIN, max(ys) + MARGIN
        if y1 - y0 < 14:   # the y range is the picture's width: room for the caption
            y0, y1 = (y0 + y1) / 2 - 7, (y0 + y1) / 2 + 7
        box = (x0 * PX, y0 * PX, x1 * PX, y1 * PX)
        w, h = int(round((x1 - x0) * PX * SCALE)), int(round((y1 - y0) * PX * SCALE))
        silk = part["side"]
        sides = [silk] if part["smd"] else [silk, "B" if silk == "F" else "F"]

        # The scans show the board upright, x downwards. From the front +y is to the left, from
        # the back (the board turned over about its long side) +y is to the right.
        def view(side, x, y):
            u, v = (x - x0) * PX * SCALE, (y - y0) * PX * SCALE
            return (h - v, u) if side == "F" else (v, u)

        # The front scan is the better registered one: fit there first, then the back near it.
        shifts = {}
        if "F" in sides:
            shifts["F"] = (fit(grays["F"], part, base, 0.6) if part["smd"]
                           else fit(grays["F"], part, (0.0, 0.0), 1.8))
        if "B" in sides:
            shifts["B"] = fit(grays["B"], part, shifts.get("F", (0.0, 0.0)), 1.2)

        halves = []
        for side in sides:
            dx, dy = shifts[side]
            sbox = (box[0] + dx * PX, box[1] + dy * PX, box[2] + dx * PX, box[3] + dy * PX)
            img = scans[side].crop(tuple(int(round(v)) for v in sbox)).resize((w, h), Image.LANCZOS)
            img = img.transpose(Image.ROTATE_270 if side == "F" else Image.TRANSPOSE)
            d = ImageDraw.Draw(img)
            cu, cv = view(side, sum(xs) / len(xs), sum(ys) / len(ys))
            iw, ih = img.size
            for num, x, y, pw, ph, shape in part["pads"]:
                u, v = view(side, x, y)
                # the view turns the board a quarter: the pad's x size runs down (v), y across (u)
                a = ph * PX * SCALE / 2 + 5
                b = pw * PX * SCALE / 2 + 5
                colour = (230, 30, 30) if num == "1" else (255, 210, 0)
                if shape == "round":
                    d.ellipse((u - a, v - b, u + a, v + b), outline=colour, width=3)
                else:
                    d.rectangle((u - a, v - b, u + a, v + b), outline=colour, width=3)
                label = f"{num}: {IN14[num]}" if ref.startswith("NX") else num
                tw = d.textlength(label, font=font)
                # number beside the pad, on the side away from the part's centre
                du, dv = u - cu, v - cv
                if abs(dv) * iw >= abs(du) * ih:
                    tx, ty = u - tw / 2, v + (b + 4 if dv > 0 else -b - 32)
                else:
                    tx, ty = (u + a + 4 if du > 0 else u - a - 4 - tw), v - 14
                d.rectangle((tx - 3, ty - 1, tx + tw + 3, ty + 29), fill=colour)
                d.text((tx, ty), label, fill=(0, 0, 0) if num != "1" else (255, 255, 255), font=font)
            halves.append((side, img))

        names = {"F": "Front", "B": "Back"}
        head = 60
        iw, ih = halves[0][1].size
        sheet = Image.new("RGB", (len(halves) * iw + (len(halves) - 1) * 30, ih + head + 40), "white")
        d = ImageDraw.Draw(sheet)
        d.text((10, 12), f"{ref}  {part['value']}", fill=(0, 0, 0), font=title_font)
        for i, (side, img) in enumerate(halves):
            sheet.paste(img, (i * (iw + 30), head))
            note = "silkscreen side" if side == silk else "other side"
            d.text((i * (iw + 30) + 10, head + ih + 8), f"{names[side]} ({note})", fill=(0, 0, 0), font=small)
        out = os.path.join(outdir, f"{ref}.jpg")
        sheet.save(out, quality=88)
        print("wrote", out, "shift", {k: tuple(round(c, 2) for c in v) for k, v in shifts.items()})


if __name__ == "__main__":
    if sys.argv[1] == "dump":
        dump(sys.argv[2])
    else:
        render(*sys.argv[2:6])
