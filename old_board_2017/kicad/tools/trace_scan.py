#!/usr/bin/env python3
"""Traces the 2017 copper from flatbed scans of the bare board into tracks, vias and copper areas.

    python3 trace_scan.py pads.json out.json [debug-dir]

Needs numpy, scipy, opencv-python, scikit-image and Pillow. gen_pcb.py `trace` runs it (set
SCAN_PYTHON to an interpreter that has them) and imports the result.

The scans are old_board_2017/images/scan-top.jpg (the NodeMCU side, B.Cu here) and scan-bottom.jpg (the
tube side, F.Cu). They are about 6.7 px/mm, so the result is the 2017 routing to within about
0.15 mm: the paths, layers, vias and track widths of the original, redrawn as clean KiCad tracks.

pads.json holds the footprint pads as placed (mm, KiCad frame, with the nets from the schematic).
Each copper island takes the net most of its pads have; islands without pads take the net of the
island they meet through a via or across a gap. The largest island on each side is the ground pour
and is left to the GND zones.
"""
import collections
import json
import math
import os
import sys

import cv2
import numpy as np
from PIL import Image
from scipy import ndimage
from skimage.morphology import skeletonize

HERE = os.path.dirname(os.path.abspath(__file__))
IMAGES = os.path.join(os.path.dirname(os.path.dirname(HERE)), "images")
S = 20.0                        # px/mm in the board frame
X0, Y0, X1, Y1 = 99.5, 99.5, 285.5, 156.0
THRESH = 60                     # grey level between solder mask over copper and over bare board
VALLEY = int(os.environ.get("SCAN_VALLEY", "10"))   # black-hat depth that marks a thin gap
WIDTHS = [0.25, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.2, 1.5, 2.0]
# scan file, copper side, and where the five holes H1..H5 land (corners of the image).
SCANS = {"B": ("scan-top.jpg", {"H1": "tl", "H3": "tr", "H2": "bl", "H4": "br", "H5": "c"}),
         "F": ("scan-bottom.jpg", {"H1": "tr", "H3": "tl", "H2": "br", "H4": "bl", "H5": "c"})}


def fit(src, dst):
    a = np.hstack([np.asarray(src, float), np.ones((len(src), 1))])
    m, *_ = np.linalg.lstsq(a, np.asarray(dst, float), rcond=None)
    return m


def register(img, holes, corners, tht):
    """Affine map board mm -> scan px: from the five mounting holes, refined on the round pads."""
    g = np.asarray(img.convert("L")).astype(float)
    lab, n = ndimage.label(g > 200)
    blobs = []
    for i, sl in enumerate(ndimage.find_objects(lab)):
        a = (lab[sl] == i + 1).sum()
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if 120 < a < 400 and 0.7 < h / w < 1.4:
            cy, cx = ndimage.center_of_mass(lab[sl] == i + 1)
            blobs.append((cx + sl[1].start, cy + sl[0].start))
    blobs = np.array(blobs)
    H, W = g.shape
    want = {"tl": (0, 0), "tr": (W, 0), "bl": (0, H), "br": (W, H), "c": (W / 2, H / 2)}
    src, dst = [], []
    for h, c in corners.items():
        t = np.array(want[c])
        b = blobs[np.argmin(np.hypot(*(blobs - t).T))]
        src.append(holes[h]); dst.append(b)
    m = fit(src, dst)
    bl = ndimage.gaussian_filter(g, 1.5)
    for _ in range(2):
        src, dst = [], []
        for x, y in tht:
            px, py = np.array([x, y, 1.0]) @ m
            x0, y0 = int(px) - 6, int(py) - 6
            w = bl[y0:y0 + 13, x0:x0 + 13]
            if w.shape != (13, 13):
                continue
            ww = np.clip(w - np.percentile(w, 60), 0, None)
            if ww.sum() < 1:
                continue
            yy, xx = np.mgrid[0:13, 0:13]
            src.append((x, y)); dst.append(((ww * xx).sum() / ww.sum() + x0, (ww * yy).sum() / ww.sum() + y0))
        m = fit(src, dst)
        err = np.hypot(*(np.hstack([np.array(src), np.ones((len(src), 1))]) @ m - np.array(dst)).T)
        keep = err < np.percentile(err, 80)
        m = fit(np.array(src)[keep], np.array(dst)[keep])
    return m


def rectify(img, m):
    yy, xx = np.mgrid[0:int((Y1 - Y0) * S), 0:int((X1 - X0) * S)]
    mx, my = X0 + (xx + 0.5) / S, Y0 + (yy + 0.5) / S
    px = mx * m[0, 0] + my * m[1, 0] + m[2, 0]
    py = mx * m[0, 1] + my * m[1, 1] + m[2, 1]
    g = np.asarray(img.convert("L")).astype(float)
    return np.clip(ndimage.map_coordinates(g, [py, px], order=3, mode="nearest"), 0, 255).astype(np.uint8)


def px(x, y):
    return int(round((x - X0) * S)), int(round((y - Y0) * S))


def mmxy(c, r):
    return X0 + (c + 0.5) / S, Y0 + (r + 0.5) / S


def main(pads_json, out_json, dbg=None):
    pads = json.load(open(pads_json))
    holes = {p["ref"]: (p["x"], p["y"]) for p in pads if p["ref"] in ("H1", "H2", "H3", "H4", "H5")}
    pads = [p for p in pads if p["num"] and not p["ref"].startswith("H")]
    tht = [(p["x"], p["y"]) for p in pads if p["tht"]]
    lab, clean, padmask, big, pour, pourisl, cumask, plain, split_from = {}, {}, {}, {}, {}, {}, {}, {}, {}
    for side, (fn, corners) in SCANS.items():
        img = Image.open(os.path.join(IMAGES, fn))
        m = register(img, holes, corners, tht)
        g = rectify(img, m)
        pm = np.zeros(g.shape, np.uint8)
        for p in pads:
            if not (p["tht"] or p["side"] == side):
                continue
            c = px(p["x"], p["y"])
            cv2.ellipse(pm, c, (int(max(p["w"], 1) * S / 2 + 6), int(max(p["h"], 1) * S / 2 + 6)), 0, 0, 360, 1, -1)
        silk = cv2.dilate(((g > 135) & (pm == 0)).astype(np.uint8), np.ones((5, 5), np.uint8))
        cl = cv2.inpaint(g, silk * 255, 6, cv2.INPAINT_TELEA)
        cu = cv2.GaussianBlur(cl, (3, 3), 0) > THRESH
        # thin isolation gaps between pours are only 2 px wide in the scan: find them as dark valleys
        bh = cv2.morphologyEx(cl, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
        lab[side], n = ndimage.label(cu)
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(2.6 * S) | 1, int(2.6 * S) | 1))
        wide = cv2.morphologyEx(cu.astype(np.uint8), cv2.MORPH_OPEN, k) > 0
        pr, npr = ndimage.label(wide & (bh < VALLEY))
        area = np.bincount(pr.ravel(), minlength=npr + 1)
        pour[side] = np.where(area >= 4 * S * S, np.arange(npr + 1), 0)[pr]
        widepix = np.bincount(lab[side][wide], minlength=n + 1)
        pl = np.nonzero(widepix >= 30 * S * S)[0]
        plain[side] = lab[side].copy()
        # inside the pour islands, thin gaps split off tracks that run through the pour
        inpour = np.isin(lab[side], pl[pl > 0]) & (bh < VALLEY)
        sub, ns = ndimage.label(inpour)
        L = np.where(np.isin(lab[side], pl[pl > 0]), 0, lab[side])
        L[inpour] = sub[inpour] + n
        hole = cu & (L == 0)
        if hole.any():                         # gap pixels: nearest piece
            _, (iy, ix) = ndimage.distance_transform_edt(L == 0, return_indices=True)
            L[hole] = L[iy[hole], ix[hole]]
        split_from[side] = n                   # labels above this are pieces cut out of a pour
        lab[side], n = L, n + ns
        widepix = np.bincount(lab[side][wide], minlength=n + 1)
        pourisl[side] = set(np.nonzero(widepix >= 30 * S * S)[0].tolist()) - {0}
        cumask[side] = cu
        clean[side] = cl.astype(float)
        big[side] = int(np.argmax(np.bincount(lab[side].ravel())[1:])) + 1
        if dbg:
            Image.fromarray(cl).save(os.path.join(dbg, f"clean_{side}.png"))
        print(f"{side}: {fn}, {n} copper islands", file=sys.stderr)

    def label_at(side, x, y, r0, r1=None):
        cx, cy = px(x, y)
        R = int((r1 or r0) * S) + 1
        L = lab[side]
        if not (R <= cx < L.shape[1] - R and R <= cy < L.shape[0] - R):
            return 0
        sub = L[cy - R:cy + R + 1, cx - R:cx + R + 1]
        yy, xx = np.mgrid[-R:R + 1, -R:R + 1]
        d = np.hypot(xx, yy) / S
        m = (d <= (r1 or r0)) & (d >= (r0 if r1 else 0)) & (sub > 0)
        return collections.Counter(sub[m].tolist()).most_common(1)[0][0] if m.any() else 0

    # --- pads and vias on the islands -------------------------------------------------------------
    votes = collections.defaultdict(collections.Counter)
    members = collections.defaultdict(list)
    padinfo = []                       # (side, x, y, radius, net)
    for p in pads:
        for side in ("FB" if p["tht"] else p["side"]):
            L = label_at(side, p["x"], p["y"], min(p["w"], p["h"]) * 0.35)
            if L and L not in pourisl[side] and p["net"] and not p["net"].startswith("unconnected"):
                votes[(side, L)][p["net"]] += 1
                members[(side, L)].append(f'{p["ref"]}.{p["num"]}')
            padinfo.append((side, p["x"], p["y"], max(p["w"], p["h"]) / 2, p["net"], min(p["w"], p["h"]) / 2))

    def ring_ok(side, x, y):
        cx, cy = px(x, y)
        L, g = plain[side], clean[side]
        if not (12 < cx < L.shape[1] - 12 and 12 < cy < L.shape[0] - 12):
            return False
        yy, xx = np.mgrid[-11:12, -11:12]
        d = np.hypot(xx, yy)
        ring, core = (d >= 5) & (d <= 9), d <= 2.5
        sl, sg = L[cy - 11:cy + 12, cx - 11:cx + 12], g[cy - 11:cy + 12, cx - 11:cx + 12]
        return (sl[ring] > 0).mean() > 0.85 and sg[core].mean() < sg[ring].mean() - 18

    dots = {}
    for side in "FB":
        g = clean[side]
        dog = ndimage.gaussian_filter(g, 1.2) - ndimage.gaussian_filter(g, 5)
        ys, xs = np.where((dog == ndimage.minimum_filter(dog, 11)) & (dog < -9))
        cand = [mmxy(c, r) for c, r in zip(xs, ys)]
        dots[side] = np.array([c for c in cand if ring_ok(side, *c)]).reshape(-1, 2)
    pxy = np.array([(x, y, r) for _, x, y, r, _, _ in padinfo])
    vias = []
    for x, y in dots["F"]:
        d = np.hypot(dots["B"][:, 0] - x, dots["B"][:, 1] - y)
        if not len(d) or d.min() > 0.35:
            continue
        bx, by = dots["B"][int(np.argmin(d))]
        vx, vy = (x + bx) / 2, (y + by) / 2
        if (np.hypot(pxy[:, 0] - vx, pxy[:, 1] - vy) < pxy[:, 2] + 0.3).any():
            continue
        vias.append([vx, vy, label_at("F", vx, vy, 0.25, 0.45), label_at("B", vx, vy, 0.25, 0.45)])

    if dbg:
        allm = collections.defaultdict(list)
        for p in pads:
            for side in ("FB" if p["tht"] else p["side"]):
                L = label_at(side, p["x"], p["y"], min(p["w"], p["h"]) * 0.35)
                allm[f"{side}{L}" if L not in pourisl[side] else f"{side}pour{L}"].append(f'{p["ref"]}.{p["num"]}')
        json.dump({"islands": allm, "vias": vias}, open(os.path.join(dbg, "islands.json"), "w"))

    # --- nets per island: own pads, then through vias ---------------------------------------------
    net = {k: v.most_common(1)[0][0] for k, v in votes.items()}
    # Islands whose pads disagree are left out (and listed): too coarse to tell which is right,
    # and a missing track shows as a ratsnest line where a wrong one would be a short.
    conflicts = []
    for k, v in votes.items():
        if len(v) > 1:
            conflicts.append({"side": k[0], "nets": dict(v), "pads": members[k]})
            print(f"copper joins nets {dict(v)} on {k[0]}: {' '.join(members[k])}", file=sys.stderr)
    skip = {k for k, v in votes.items() if len(v) > 1}
    for _ in range(4):
        for vx, vy, lf, lb in vias:
            a, b = ("F", lf), ("B", lb)
            if lf in pourisl["F"] or lb in pourisl["B"]:
                continue
            if a in net and b not in net and lb:
                net[b] = net[a]
            elif b in net and a not in net and lf:
                net[a] = net[b]

    # --- pours: regions of wide copper, net from the pads joined to them by thermal spokes ---------
    pvotes = collections.defaultdict(collections.Counter)
    for p in pads:
        if not p["net"] or p["net"].startswith("unconnected"):
            continue
        for side in ("FB" if p["tht"] else p["side"]):
            cx, cy = px(p["x"], p["y"])
            r = max(p["w"], p["h"]) / 2
            ring, out = [], []
            for a in np.linspace(0, 2 * np.pi, 32, endpoint=False):
                for rr, lst in ((r + 0.2, ring), (r + 0.3, ring), (r + 0.9, out), (r + 1.3, out)):
                    x, y = px(p["x"] + rr * np.cos(a), p["y"] + rr * np.sin(a))
                    if 0 <= y < cumask[side].shape[0] and 0 <= x < cumask[side].shape[1]:
                        lst.append((cumask[side][y, x], pour[side][y, x]))
            rc = [bool(c) for c, _ in ring[1::2]]          # copper around the clearance ring, in order
            runs = sum(1 for i in range(len(rc)) if rc[i] and not rc[i - 1])
            if runs < 2:
                continue                       # no thermal spokes: not joined to the pour
            own = label_at(side, p["x"], p["y"], min(p["w"], p["h"]) * 0.35)
            if own not in pourisl[side]:
                continue                       # its copper is a separate island
            regs = collections.Counter(q for _, q in out if q)
            if regs:
                pvotes[(side, regs.most_common(1)[0][0])][p["net"]] += 1
    # The scans are too coarse to read every thermal spoke: a pour is GND unless a clear majority
    # of at least two pads says otherwise.
    pnet = {}
    for k, v in pvotes.items():
        nm, c = v.most_common(1)[0]
        pnet[k] = nm if nm != "GND" and c >= 2 and c >= 0.6 * sum(v.values()) else "GND"
        if pnet[k] != "GND":
            print(f"pour {k} is {nm}: {dict(v)}", file=sys.stderr)

    # --- geometry: skeleton paths per island ------------------------------------------------------
    tracks, areas, ends = [], [], []
    for side in "FB":
        L = lab[side]
        keep = np.zeros(L.shape, bool)
        for s, x, y, r, _, rmin in padinfo:          # pads are drawn by the footprints, not tracks
            if s == side:
                c = px(x, y)
                cv2.circle(keep.view(np.uint8), c, int(rmin * S), 1, -1)
        for vx, vy, *_ in vias:
            cv2.circle(keep.view(np.uint8), px(vx, vy), int(0.35 * S), 1, -1)
        objs = ndimage.find_objects(L)
        for i, sl in enumerate(objs):
            lid = i + 1
            if lid in pourisl[side] or sl is None:
                continue
            sl = (slice(max(sl[0].start - 2, 0), sl[0].stop + 2), slice(max(sl[1].start - 2, 0), sl[1].stop + 2))
            m = L[sl] == lid
            if m.sum() < 40:
                continue
            dt = ndimage.distance_transform_edt(m)
            sk = skeletonize(m) & ~keep[sl]
            length = sk.sum() / S
            if length < 0.3:
                continue
            nm = net.get((side, lid), "")
            if (side, lid) in skip:
                continue
            if lid > split_from[side] and (side, lid) not in votes:
                continue                       # a piece of a pour without pads of its own
            width = 2 * np.median(dt[sk]) / S
            if width > 1.8 or m.sum() / S / S > 2.5 * max(length, 0.1) * 1.0 and width > 1.2:
                cs, _ = cv2.findContours(m.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                for c in cs:
                    c = cv2.approxPolyDP(c, 1.0, True)[:, 0, :]
                    if len(c) >= 3:
                        areas.append({"side": side, "net": nm, "pts": [mmxy(x + sl[1].start, y + sl[0].start) for x, y in c]})
                continue
            for path in paths(sk):
                pts = [(c + sl[1].start, r + sl[0].start) for r, c in path]
                w = 2 * np.median([dt[r, c] for r, c in path]) / S
                w = min(WIDTHS, key=lambda v: abs(v - w))
                pts = rdp(pts, 1.2)
                mm_pts = [mmxy(*p) for p in pts]
                tracks.append({"side": side, "net": nm, "w": w, "pts": mm_pts, "island": lid})

    # --- join path ends to pads and vias they stop at; drop skeleton spurs -------------------------
    vxy = np.array([(v[0], v[1]) for v in vias]).reshape(-1, 2)

    def anchor(side, x, y):
        best = None
        for s, px_, py_, r, pnet, rmin in padinfo:
            if s != side:
                continue
            d = math.hypot(px_ - x, py_ - y)
            if d < r + 0.25 and (best is None or d < best[0]):
                best = (d, px_, py_, pnet)
        if len(vxy):
            dv = np.hypot(vxy[:, 0] - x, vxy[:, 1] - y)
            j = int(np.argmin(dv))
            if dv[j] < 0.75 and (best is None or dv[j] < best[0]):
                best = (dv[j], vxy[j, 0], vxy[j, 1], None)
        return best

    def plen(t):
        return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(t["pts"], t["pts"][1:]))

    def endkey(p):
        return (round(p[0], 2), round(p[1], 2))
    for _ in range(3):                      # spurs: short paths with a free end (not at a pad, via or path)
        cnt = collections.Counter(endkey(t["pts"][e]) for t in tracks for e in (0, -1))
        keep_t = []
        for t in tracks:
            free = [e for e in (0, -1) if cnt[endkey(t["pts"][e])] == 1 and not anchor(t["side"], *t["pts"][e])]
            joined = [e for e in (0, -1) if cnt[endkey(t["pts"][e])] > 1]
            if free and joined and plen(t) < 1.2:
                continue
            if free and len(free) == 2 and plen(t) < 0.6:
                continue
            keep_t.append(t)
        tracks = keep_t
    cnt = collections.Counter(endkey(t["pts"][e]) for t in tracks for e in (0, -1))
    for t in tracks:
        for end in (0, -1):
            if cnt[endkey(t["pts"][end])] > 1:
                continue
            best = anchor(t["side"], *t["pts"][end])
            if best:
                if end == 0:
                    t["pts"].insert(0, (best[1], best[2]))
                else:
                    t["pts"].append((best[1], best[2]))
                if not t["net"] and best[3]:
                    t["net"] = best[3]
            else:
                ends.append((t, end))

    # --- bridge breaks: dangling ends that face each other within 1.6 mm--------------------------
    def direction(t, end):
        p = np.array(t["pts"][end]); q = np.array(t["pts"][1 if end == 0 else -2])
        v = p - q
        n = np.hypot(*v)
        return v / n if n else v
    used = set()
    bridges = 0
    for a in range(len(ends)):
        ta, ea = ends[a]
        if a in used:
            continue
        pa, da = np.array(ta["pts"][ea]), direction(ta, ea)
        best = None
        for b in range(len(ends)):
            tb, eb = ends[b]
            if b == a or b in used or tb is ta or tb["side"] != ta["side"]:
                continue
            if ta["net"] and tb["net"] and ta["net"] != tb["net"]:
                continue
            pb = np.array(tb["pts"][eb])
            v = pb - pa
            d = np.hypot(*v)
            if d > 1.6 or d < 1e-6:
                continue
            u = v / d
            if np.dot(u, da) < 0.6 or np.dot(-u, direction(tb, eb)) < 0.6:
                continue
            if best is None or d < best[0]:
                best = (d, b)
        if best:
            b = best[1]
            used.add(a); used.add(b)
            tb, eb = ends[b]
            nm = ta["net"] or tb["net"]
            ta["net"] = ta["net"] or nm
            tb["net"] = tb["net"] or nm
            tracks.append({"side": ta["side"], "net": nm, "w": min(ta["w"], tb["w"]),
                           "pts": [tuple(pa), tuple(tb["pts"][eb])], "island": -1})
            bridges += 1
    # vias the hole finder missed: a free end on F and one on B at the same place
    fe = [(t, e) for t, e in ends if t["side"] == "F"]
    be = [(t, e) for t, e in ends if t["side"] == "B"]
    extra = 0
    taken = set()
    for tf, ef in fe:
        pf = np.array(tf["pts"][ef])
        best = None
        if not tf["net"] or (len(pxy) and (np.hypot(pxy[:, 0] - pf[0], pxy[:, 1] - pf[1]) < pxy[:, 2] + 0.5).any()):
            continue
        for j, (tb, eb) in enumerate(be):
            if j in taken or tf["net"] != tb["net"]:
                continue
            d = np.hypot(*(np.array(tb["pts"][eb]) - pf))
            if d < 0.6 and (best is None or d < best[0]):
                best = (d, j)
        if best:
            j = best[1]; taken.add(j)
            tb, eb = be[j]
            v = tuple((pf + np.array(tb["pts"][eb])) / 2)
            for t, e in ((tf, ef), (tb, eb)):
                if e == 0:
                    t["pts"].insert(0, v)
                else:
                    t["pts"].append(v)
            nm = tf["net"] or tb["net"]
            tf["net"] = tf["net"] or nm; tb["net"] = tb["net"] or nm
            vias.append([v[0], v[1], -1, -1, nm])
            extra += 1
    # nets for islands that only got one through a bridge
    by_island = collections.defaultdict(list)
    for t in tracks:
        by_island[(t["side"], t["island"])].append(t)
    for _ in range(3):
        for k, ts in by_island.items():
            nm = next((t["net"] for t in ts if t["net"]), "")
            if nm and k[1] != -1:
                for t in ts:
                    t["net"] = t["net"] or nm
    for side in "FB":
        P = pour[side]
        for q in np.unique(P):
            if not q or pnet.get((side, q), "GND") == "GND":
                continue                       # GND: the board-wide GND zones cover it
            cs, _ = cv2.findContours((P == q).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for c in cs:
                c = cv2.approxPolyDP(c, 2.0, True)[:, 0, :]
                if len(c) >= 3 and cv2.contourArea(c) > 2 * S * S:
                    # grow back over the gap the opening took off, the zone fill keeps the clearances
                    areas.append({"side": side, "net": pnet[(side, q)], "pour": True,
                                  "pts": [mmxy(x, y) for x, y in c]})
    vias_out = []
    for v in vias:
        vx, vy, lf, lb = v[:4]
        if len(v) > 4:
            vias_out.append({"x": vx, "y": vy, "net": v[4]})
            continue
        pf = pour["F"][px(vx, vy)[1], px(vx, vy)[0]]
        pb = pour["B"][px(vx, vy)[1], px(vx, vy)[0]]
        nm = net.get(("F", lf)) or net.get(("B", lb)) or pnet.get(("F", pf)) or pnet.get(("B", pb)) or ""
        vias_out.append({"x": vx, "y": vy, "net": nm})
    json.dump({"tracks": tracks, "vias": vias_out, "areas": areas, "conflicts": conflicts}, open(out_json, "w"))
    print(f"{len(tracks)} track paths ({bridges} bridged breaks), {len(vias_out)} vias ({extra} from track ends), {len(areas)} copper areas; "
          f"{sum(1 for t in tracks if not t['net'])} paths without a net", file=sys.stderr)


def paths(sk):
    """Split a one-pixel skeleton into paths between end points and junctions."""
    rr, cc = np.nonzero(sk)
    pix = set(zip(rr.tolist(), cc.tolist()))

    def nb(p):
        r, c = p
        return [(r + dr, c + dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1)
                if (dr or dc) and (r + dr, c + dc) in pix]
    deg = {p: len(nb(p)) for p in pix}
    nodes = {p for p, d in deg.items() if d != 2}
    seen = set()
    out = []
    for n in nodes:
        for q in nb(n):
            if (n, q) in seen:
                continue
            path = [n, q]
            seen.add((n, q))
            prev, cur = n, q
            while cur not in nodes:
                nxt = [x for x in nb(cur) if x != prev and x not in path[-3:]]
                if not nxt:
                    break
                prev, cur = cur, nxt[0]
                path.append(cur)
            seen.add((cur, prev))
            if len(path) >= 4:
                out.append(path)
    # loops without nodes
    rest = pix - {p for pth in out for p in pth} - nodes
    while rest:
        start = rest.pop()
        path = [start]
        cur, prev = start, None
        while True:
            nxt = [x for x in nb(cur) if x != prev and x in rest]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
            rest.discard(cur)
            path.append(cur)
        if len(path) >= 6:
            out.append(path + [start])
    return out


def rdp(pts, eps):
    if len(pts) < 3:
        return pts
    a, b = np.array(pts[0], float), np.array(pts[-1], float)
    ab = b - a
    n = np.hypot(*ab)
    p = np.array(pts, float)
    d = np.abs(ab[0] * (p[:, 1] - a[1]) - ab[1] * (p[:, 0] - a[0])) / n if n else np.hypot(*(p - a).T)
    i = int(np.argmax(d))
    if d[i] > eps:
        return rdp(pts[:i + 1], eps)[:-1] + rdp(pts[i:], eps)
    return [pts[0], pts[-1]]


if __name__ == "__main__":
    main(*sys.argv[1:])
