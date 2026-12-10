"""Ruter forbindelser som Freerouting ikke klarer: på et mellomlag (In1.Cu, In2.Cu, så B.Cu/F.Cu) med vias,
og finner vei ut fra tette pads på padens eget lag. Enkel A* på et 0,05 mm-rutenett med klaring etter
nettklassene, kortkant, NPTH-hull og keepout-soner. Ingen via-in-pad.

  kicad-python tools/rute_rest.py kort.kicad_pcb drc.json [nett,nett]   (drc.json fra kicad-cli pcb drc --format json)
  PAIR=k ruter bare par nr. k fra DRC-lista."""
import heapq, json, math, os, re, sys
import pcbnew
from PIL import Image, ImageDraw

P, DRC = sys.argv[1], sys.argv[2]
RES = 0.05
W_MAX = 0.2   # gjenstående forbindelser er signaler/lav strøm: smalt spor kommer ut mellom fine pads
EDGE_CLR, HOLE_CLR = 0.5, 0.3
MARGIN = 0.03  # ekstra klaring: rutenettet på 0,05 mm gir ellers avrundingsfeil (0,18 mot 0,2 mm)
b = pcbnew.LoadBoard(P)
mm = pcbnew.ToMM
FM = pcbnew.FromMM
bb = b.GetBoardEdgesBoundingBox()
X0, Y0, X1, Y1 = mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom())
X0, Y0 = math.floor(X0 / RES) * RES, math.floor(Y0 / RES) * RES
NX, NY = int((X1 - X0) / RES) + 1, int((Y1 - Y0) / RES) + 1
COPPER = [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]

pro = json.load(open(P.replace(".kicad_pcb", ".kicad_pro")))
ns = pro["net_settings"]
CLS = {c["name"]: c for c in ns["classes"]}
PAT = [(re.compile("^" + re.escape(p["pattern"]).replace(r"\*", ".*") + "$"), p["netclass"]) for p in ns["netclass_patterns"]]


def ncls(net):
    for rx, c in PAT:
        if rx.match(net):
            return CLS[c]
    return CLS["Default"]


def px(x, y):
    return ((x - X0) / RES, (y - Y0) / RES)


def build(layer, net, w):
    """Bitmap der 255 = senterlinjen til et nytt spor (bredde w) på `layer` kan ikke ligge her."""
    im = Image.new("L", (NX, NY), 0)
    d = ImageDraw.Draw(im)
    myc = ncls(net)["clearance"] + MARGIN
    # kortkant
    e = (EDGE_CLR + w / 2) / RES
    d.rectangle([0, 0, NX, e], fill=255); d.rectangle([0, NY - e, NX, NY], fill=255)
    d.rectangle([0, 0, e, NY], fill=255); d.rectangle([NX - e, 0, NX, NY], fill=255)
    for t in b.GetTracks():
        if t.GetNetname() == net:
            continue
        c = max(myc, ncls(t.GetNetname())["clearance"])
        if t.GetClass() == "PCB_VIA":
            r = (mm(t.GetWidth(pcbnew.F_Cu)) / 2 + c + w / 2) / RES
            cx, cy = px(mm(t.GetPosition().x), mm(t.GetPosition().y))
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
        elif t.GetLayer() == layer:
            ww = (mm(t.GetWidth()) + 2 * c + w) / RES
            a = px(mm(t.GetStart().x), mm(t.GetStart().y)); z = px(mm(t.GetEnd().x), mm(t.GetEnd().y))
            d.line([a, z], fill=255, width=max(1, math.ceil(ww)))
            for q in (a, z):
                d.ellipse([q[0] - ww / 2, q[1] - ww / 2, q[0] + ww / 2, q[1] + ww / 2], fill=255)
    for f in b.GetFootprints():
        for p in f.Pads():
            npth = p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH
            if npth:
                r = (mm(max(p.GetDrillSize().x, p.GetDrillSize().y)) / 2 + EDGE_CLR + w / 2) / RES
                cx, cy = px(mm(p.GetPosition().x), mm(p.GetPosition().y))
                d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
                continue
            if not p.IsOnLayer(layer) or p.GetNetname() == net:
                # hull i egne/andre THT-pads må uansett holde hullklaring
                if p.GetDrillSize().x > 0 and p.GetNetname() != net:
                    r = (mm(p.GetDrillSize().x) / 2 + HOLE_CLR + w / 2) / RES
                    cx, cy = px(mm(p.GetPosition().x), mm(p.GetPosition().y))
                    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
                continue
            c = max(myc, ncls(p.GetNetname())["clearance"])
            pb = p.GetBoundingBox()
            g = c + w / 2
            a = px(mm(pb.GetLeft()) - g, mm(pb.GetTop()) - g); z = px(mm(pb.GetRight()) + g, mm(pb.GetBottom()) + g)
            d.rectangle([a, z], fill=255)
    zones = list(b.Zones()) + [z for f in b.GetFootprints() for z in f.Zones()]
    for z in zones:
        if z.GetIsRuleArea() and z.GetLayerSet().Contains(layer) and z.GetDoNotAllowTracks():
            o = z.Outline()
            for k in range(o.OutlineCount()):
                ol = o.Outline(k)
                pts = [px(mm(ol.CPoint(i).x), mm(ol.CPoint(i).y)) for i in range(ol.PointCount())]
                d.polygon(pts, fill=255)
                d.line(pts + [pts[0]], fill=255, width=max(1, math.ceil(w / RES)))
    return im.load()


def free(bm, x, y):
    i, j = int(round((x - X0) / RES)), int(round((y - Y0) / RES))
    return 0 <= i < NX and 0 <= j < NY and bm[i, j] == 0


def line_free(bm, a, z):
    n = max(2, int(math.dist(a, z) / (RES / 2)))
    return all(free(bm, a[0] + (z[0] - a[0]) * k / n, a[1] + (z[1] - a[1]) * k / n) for k in range(n + 1))


def astar(bm, s, g):
    si, sj = int(round((s[0] - X0) / RES)), int(round((s[1] - Y0) / RES))
    gi, gj = int(round((g[0] - X0) / RES)), int(round((g[1] - Y0) / RES))
    D = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
    h = lambda i, j: math.hypot(i - gi, j - gj)
    openq = [(h(si, sj), 0.0, si, sj, -1)]
    best = {(si, sj, -1): 0.0}; prev = {}
    n = 0
    while openq:
        f, gc, i, j, dk = heapq.heappop(openq)
        n += 1
        if n > 8_000_000:
            return None
        if (i, j) == (gi, gj):
            path = [(i, j)]; st = (i, j, dk)
            while st in prev:
                st = prev[st]; path.append((st[0], st[1]))
            return [(X0 + a * RES, Y0 + c * RES) for a, c in reversed(path)]
        for k, (di, dj) in enumerate(D):
            ni, nj = i + di, j + dj
            if not (0 <= ni < NX and 0 <= nj < NY):
                continue
            if bm[ni, nj] and (ni, nj) != (gi, gj):
                continue
            ng = gc + (1.4142 if di and dj else 1.0) + (0.6 if dk not in (-1, k) else 0.0)
            st = (ni, nj, k)
            if ng < best.get(st, 1e18):
                best[st] = ng; prev[st] = (i, j, dk)
                heapq.heappush(openq, (ng + h(ni, nj), ng, ni, nj, k))
    return None


def simplify(pts):
    out = [pts[0]]
    for k in range(1, len(pts) - 1):
        a, m, z = out[-1], pts[k], pts[k + 1]
        if abs((m[0] - a[0]) * (z[1] - a[1]) - (m[1] - a[1]) * (z[0] - a[0])) > 1e-9:
            out.append(m)
    out.append(pts[-1])
    return out


def add_track(net, layer, a, z, w):
    t = pcbnew.PCB_TRACK(b)
    t.SetStart(pcbnew.VECTOR2I(FM(a[0]), FM(a[1]))); t.SetEnd(pcbnew.VECTOR2I(FM(z[0]), FM(z[1])))
    t.SetWidth(FM(w)); t.SetLayer(layer); t.SetNet(b.FindNet(net)); b.Add(t)


def add_via(net, x, y, c):
    v = pcbnew.PCB_VIA(b)
    v.SetPosition(pcbnew.VECTOR2I(FM(x), FM(y))); v.SetWidth(FM(c["via_diameter"])); v.SetDrill(FM(c["via_drill"]))
    v.SetNet(b.FindNet(net)); b.Add(v)


def endpoint(desc, pos):
    """(lag, punkt) for et DRC-element."""
    x, y = pos["x"], pos["y"]
    m = re.search(r"on (F\.Cu|B\.Cu|In1\.Cu|In2\.Cu)", desc)
    if desc.startswith("Via"):
        return None, (x, y), None
    if desc.startswith("Pad"):
        ref = re.search(r"of (\S+)", desc).group(1)
        num = re.search(r"Pad (\S+)", desc).group(1)
        f = b.FindFootprintByReference(ref)
        p = [q for q in f.Pads() if q.GetNumber() == num and abs(mm(q.GetPosition().x) - x) < 0.05 and abs(mm(q.GetPosition().y) - y) < 0.05][0]
        lay = pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu
        if p.GetDrillSize().x > 0:
            lay = None  # THT: alle lag
        return lay, (mm(p.GetPosition().x), mm(p.GetPosition().y)), p
    lay = {"F.Cu": pcbnew.F_Cu, "B.Cu": pcbnew.B_Cu, "In1.Cu": pcbnew.In1_Cu, "In2.Cu": pcbnew.In2_Cu}[m.group(1)]
    # sporelement: finn nærmeste ende på et spor av dette nettet
    net = re.search(r"\[([^\]]+)\]", desc).group(1)
    best = None
    for t in b.GetTracks():
        if t.GetClass() == "PCB_TRACK" and t.GetNetname() == net and t.GetLayer() == lay:
            for q in (t.GetStart(), t.GetEnd()):
                dd = math.hypot(mm(q.x) - x, mm(q.y) - y)
                if best is None or dd < best[0]:
                    best = (dd, (mm(q.x), mm(q.y)))
    return lay, best[1], None


def own_smd_boxes(net):
    out = []
    for f in b.GetFootprints():
        for p in f.Pads():
            if p.GetNetname() == net and p.GetAttribute() in (pcbnew.PAD_ATTRIB_SMD, pcbnew.PAD_ATTRIB_CONN):
                pb = p.GetBoundingBox()
                out.append((mm(pb.GetLeft()), mm(pb.GetTop()), mm(pb.GetRight()), mm(pb.GetBottom())))
    return out


def via_ok(vx, vy, c, bms, smd):
    w = c["track_width"]; vr = c["via_diameter"] / 2; m = vr - w / 2
    for L in COPPER:
        if not free(bms[L], vx, vy):
            return False
        if not all(free(bms[L], vx + m * math.cos(k * math.pi / 4), vy + m * math.sin(k * math.pi / 4)) for k in range(8)):
            return False
    g = vr + 0.1
    return not any(l - g < vx < r + g and t - g < vy < bt + g for l, t, r, bt in smd)  # ikke via-in-pad


def via_reach(net, lay, pt, c, bms, maxr=8.0):
    """Dijkstra på padens lag fra pt til nærmeste celle der en via får plass. -> (sti, via)"""
    smd = own_smd_boxes(net)
    bm = bms[lay]
    si, sj = int(round((pt[0] - X0) / RES)), int(round((pt[1] - Y0) / RES))
    lim = int(maxr / RES)
    D = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
    dist = {(si, sj): 0.0}; prev = {}; q = [(0.0, si, sj)]
    while q:
        dcur, i, j = heapq.heappop(q)
        if dcur > dist.get((i, j), 1e18):
            continue
        x, y = X0 + i * RES, Y0 + j * RES
        if (i, j) != (si, sj) and via_ok(x, y, c, bms, smd):
            path = [(x, y)]; k = (i, j)
            while k in prev:
                k = prev[k]; path.append((X0 + k[0] * RES, Y0 + k[1] * RES))
            path.reverse(); path[0] = pt
            return path, (x, y)
        for di, dj in D:
            ni, nj = i + di, j + dj
            if abs(ni - si) > lim or abs(nj - sj) > lim or not (0 <= ni < NX and 0 <= nj < NY):
                continue
            if bm[ni, nj] and math.hypot(ni - si, nj - sj) * RES > 0.6:   # tillat å starte inne i egen pad-sone
                continue
            nd = dcur + (1.4142 if di and dj else 1.0)
            if nd < dist.get((ni, nj), 1e18):
                dist[(ni, nj)] = nd; prev[(ni, nj)] = (i, j); heapq.heappush(q, (nd, ni, nj))
    return None, None


def via_spot(net, lay, pt, c, bms):
    """Finn et via-punkt nær pt: via fri på alle lag, og stubben pt→via fri på `lay`."""
    w = c["track_width"]
    vr = c["via_diameter"] / 2
    cand = [(0.0, 0.0)] + [(r * math.cos(a * math.pi / 8), r * math.sin(a * math.pi / 8))
                            for r in (0.8, 1.0, 1.3, 1.6, 2.0, 2.5, 3.0, 3.5) for a in range(16)]
    for dx, dy in cand:
        vx, vy = round((pt[0] + dx) / RES) * RES + 0, round((pt[1] + dy) / RES) * RES
        ok = True
        for L in COPPER:
            # via er bredere enn spor: sjekk en ring rundt senteret med margin (vr - w/2)
            m = vr - w / 2
            if not all(free(bms[L], vx + m * math.cos(a), vy + m * math.sin(a)) for a in [k * math.pi / 4 for k in range(8)]) or not free(bms[L], vx, vy):
                ok = False; break
        if ok and lay is not None and not line_free(bms[lay], pt, (vx, vy)):
            ok = False
        if ok:
            return vx, vy
    return None


drc = json.load(open(DRC))
pairs = []
for u in drc["unconnected_items"]:
    net = re.search(r"\[([^\]]+)\]", u["items"][0]["description"]).group(1)
    pairs.append((net, u["items"]))
keep = pairs
PAIR = int(os.environ.get('PAIR', '-1'))
if PAIR >= 0:
    keep = [pairs[PAIR]] if PAIR < len(pairs) else []
ONLY = set(sys.argv[3].split(',')) if len(sys.argv) > 3 else None
report = []
for net, it in keep:
    if ONLY and net not in ONLY:
        continue
    c = dict(ncls(net))
    w = min(c["track_width"], float(os.environ.get("W_VBUS", "0.25")) if net == "VBUS" else W_MAX)
    c["track_width"] = w
    c["via_diameter"], c["via_drill"] = min(c["via_diameter"], 0.6), min(c["via_drill"], 0.3)
    (la, pa, _), (lz, pz, _) = [endpoint(e["description"], e["pos"]) for e in it]
    bms = {L: build(L, net, w) for L in COPPER}
    done = False
    # 1) direkte på felles lag, men bare hvis veien ikke er en stor omvei (da er et indre lag bedre)
    omvei = None
    for L in [l for l in (la, lz) if l is not None] or [pcbnew.F_Cu, pcbnew.B_Cu]:
        if (la in (None, L)) and (lz in (None, L)):
            path = astar(bms[L], pa, pz)
            if path:
                pts = simplify([pa] + path[1:-1] + [pz])
                lengde = sum(math.dist(a, z) for a, z in zip(pts, pts[1:]))
                if lengde > 2 * math.dist(pa, pz) + 3:
                    omvei = omvei or (L, pts, lengde)
                    continue
                for a, z in zip(pts, pts[1:]):
                    add_track(net, L, a, z, w)
                report.append((net, pcbnew.LayerName(L), "direkte", round(lengde, 1)))
                done = True
                break
    if done:
        continue
    # 2) via et mellomlag (In1.Cu, In2.Cu, så B.Cu og F.Cu): ender på andre lag får sti til nærmeste via-plass
    for MID in (pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu, pcbnew.F_Cu):
        ends = []
        for lay, p0 in ((la, pa), (lz, pz)):
            if lay is None or lay == MID:
                ends.append((None, [p0], p0))
            else:
                path0, v = via_reach(net, lay, p0, c, bms)
                ends.append((lay, path0, v))
        if any(e[2] is None for e in ends):
            continue
        path = astar(bms[MID], ends[0][2], ends[1][2])
        if not path:
            continue
        pts = simplify([ends[0][2]] + path[1:-1] + [ends[1][2]])
        for lay, path0, v in ends:
            if lay is not None:
                sp = simplify(path0)
                for a, z in zip(sp, sp[1:]):
                    add_track(net, lay, a, z, w)
                add_via(net, v[0], v[1], c)
        for a, z in zip(pts, pts[1:]):
            add_track(net, MID, a, z, w)
        report.append((net, pcbnew.LayerName(MID), "via", round(sum(math.dist(a, z) for a, z in zip(pts, pts[1:])), 1)))
        break
    else:
        if omvei:  # ingen vei via indre lag: ta omveien likevel
            L, pts, lengde = omvei
            for a, z in zip(pts, pts[1:]):
                add_track(net, L, a, z, w)
            report.append((net, pcbnew.LayerName(L), "direkte (omvei)", round(lengde, 1)))
        else:
            report.append((net, "FEIL", "ingen vei på noe lag"))

pcbnew.ZONE_FILLER(b).Fill(b.Zones())
b.Save(P)
for r in report:
    print(r)
