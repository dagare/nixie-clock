"""Ruter ett nett mellom to pads med A* på F.Cu/B.Cu, med via-er der det trengs. Brukes for HV-,
forsynings- og katodenett som Freerouting legger på indre lag eller ikke får til (lagregelen:
170 V, forsyninger og katoder bare på de ytre lagene). Søker i et vindu (x0,y0)–(x1,y1) i mm,
utvidet med 3 mm, på et 0,2 mm-rutenett.

  kicad-python tools/rute_fb.py NETT x0 y0 x1 y1 ref1 pad1 ref2 pad2 [gndvia]
  W (sporbredde, 0,4), CL (klaring, 0,8), VD (via-diameter, 0,8): standard er HV-verdiene.
  CL_LV: klaring mot alt som ikke er i HV-klassen (standard = CL), for lavvoltsnett som må forbi 170 V.
  gndvia: GND-via-er i vinduet regnes ikke som hindringer (flytt dem etterpå).
Kjør tools/drc.sh etterpå."""
import heapq, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pcbnew
from gen_pcb import PCB
net, x0, y0, x1, y1, r1, p1, r2, p2 = sys.argv[1], *map(float, sys.argv[2:6]), *sys.argv[6:10]
b = pcbnew.LoadBoard(PCB); M = pcbnew.FromMM; mm = pcbnew.ToMM
G = 0.2; W = float(os.environ.get("W", 0.4)); CL = float(os.environ.get("CL", 0.8)) + 0.05; VD = float(os.environ.get("VD", 0.8))
CL_LV = float(os.environ.get("CL_LV", CL - 0.05)) + 0.05
LAY = [pcbnew.F_Cu, pcbnew.B_Cu]; ALL = [pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu]
win = pcbnew.BOX2I(pcbnew.VECTOR2I(M(x0 - 3), M(y0 - 3)), pcbnew.VECTOR2I(M(x1 - x0 + 6), M(y1 - y0 + 6)))
IGN = sys.argv[10] if len(sys.argv) > 10 else ""
objs = [t for t in b.GetTracks() if t.GetNetname() != net and t.GetBoundingBox().Intersects(win) and not (IGN == "gndvia" and t.GetClass() == "PCB_VIA" and t.GetNetname() == "GND")]
objs += [p for f in b.GetFootprints() for p in f.Pads() if p.GetNetname() != net and p.GetBoundingBox().Intersects(win)]
holes = [o.GetPosition() for o in objs if o.GetClass() == "PCB_VIA" or (o.GetClass() == "PAD" and o.GetDrillSizeX() > 0)]
edge = b.GetBoardEdgesBoundingBox()
nx, ny = int((x1 - x0) / G) + 1, int((y1 - y0) / G) + 1
objs_cl = [(o, M(CL) if "HV" in o.GetNetClassName() else M(CL_LV)) for o in objs]
def P(i, j): return pcbnew.VECTOR2I(M(x0 + i * G), M(y0 + j * G))
def free(i, j, L, r):
    c = pcbnew.SHAPE_CIRCLE(P(i, j), M(r))
    for o, cl in objs_cl:
        if o.IsOnLayer(L) and o.GetEffectiveShape(L).Collide(c, cl): return False
    return True
fr = {}
for k, L in enumerate(LAY):
    for i in range(nx):
        for j in range(ny):
            fr[(i, j, k)] = free(i, j, L, W / 2)
vok = {}
def via_ok(i, j):
    if (i, j) not in vok:
        p = P(i, j)
        vok[(i, j)] = all(free(i, j, L, VD / 2) for L in ALL) and all((h - p).EuclideanNorm() > M(1.6) for h in holes)
    return vok[(i, j)]
def pad(r, n):
    return [p for p in b.FindFootprintByReference(r).Pads() if p.GetNumber() == n][0]
pa, pb = pad(r1, p1), pad(r2, p2)
def cells(pd):
    out = []
    for k, L in enumerate(LAY):
        if not pd.IsOnLayer(L): continue
        for i in range(nx):
            for j in range(ny):
                if pd.HitTest(P(i, j)): out.append((i, j, k))
    return out
S0, T = cells(pa), set(cells(pb))
for c in S0 + list(T): fr[c] = True
tx, ty = mm(pb.GetPosition().x), mm(pb.GetPosition().y)
h = lambda c: math.hypot(x0 + c[0] * G - tx, y0 + c[1] * G - ty) / G
dist = {c: 0 for c in S0}; prev = {}; pq = [(h(c), 0, c) for c in S0]; heapq.heapify(pq); end = None
while pq:
    f, g, c = heapq.heappop(pq)
    if c in T: end = c; break
    if g > dist.get(c, 1e9): continue
    i, j, k = c
    nb = [((i + di, j + dj, k), math.hypot(di, dj) + (0.4 if di and dj else 0)) for di in (-1, 0, 1) for dj in (-1, 0, 1) if di or dj]
    nb.append(((i, j, 1 - k), 15))
    for d, w in nb:
        if not (0 <= d[0] < nx and 0 <= d[1] < ny) or not fr.get(d): continue
        if d[2] != k and not via_ok(i, j): continue
        ng = g + w
        if ng < dist.get(d, 1e9):
            dist[d] = ng; prev[d] = c; heapq.heappush(pq, (ng + h(d), ng, d))
if not end: print("ingen vei", len(objs), len(S0), len(T), sum(fr.values()), len(fr), len(dist)); sys.exit(1)
path = [end]
while path[-1] in prev: path.append(prev[path[-1]])
path.reverse()
# start i padsenteret
pts = [(mm(pa.GetPosition().x), mm(pa.GetPosition().y), path[0][2])] + [(x0 + i * G, y0 + j * G, k) for i, j, k in path] + [(tx, ty, path[-1][2])]
# forenkle: behold knekkpunkter og lagskift
keep = [pts[0]]
for a, c, d in zip(pts, pts[1:], pts[2:]):
    if c[2] != d[2] or c[2] != a[2]: keep.append(c); continue
    if abs((c[0] - a[0]) * (d[1] - c[1]) - (c[1] - a[1]) * (d[0] - c[0])) > 1e-6: keep.append(c)
keep.append(pts[-1])
ni = b.FindNet(net); n = 0
for a, c in zip(keep, keep[1:]):
    if a[2] != c[2] or (a[0], a[1]) == (c[0], c[1]):
        if a[2] != c[2]:
            v = pcbnew.PCB_VIA(b); v.SetPosition(pcbnew.VECTOR2I(M(c[0]), M(c[1]))); v.SetWidth(M(VD)); v.SetDrill(M(min(0.4, VD / 2))); v.SetNet(ni); b.Add(v)
        continue
    t = pcbnew.PCB_TRACK(b); t.SetStart(pcbnew.VECTOR2I(M(a[0]), M(a[1]))); t.SetEnd(pcbnew.VECTOR2I(M(c[0]), M(c[1])))
    t.SetWidth(M(W)); t.SetLayer(LAY[a[2]]); t.SetNet(ni); b.Add(t); n += 1
print("spor", n, "lengde", round(dist[end] * G, 1), "lag", sorted({LAY[k] for _, _, k in path}))
b.Save(PCB)
