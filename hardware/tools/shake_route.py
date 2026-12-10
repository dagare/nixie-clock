#!/usr/bin/env python3
"""«Rist» plasseringen og la Freerouting prøve flere varianter parallelt.

    FREEROUTING_JAR=... JAVA=... kicad-python hardware/tools/shake_route.py \\
        [antall=6] [maks_jitter_mm=1.5] [parallelt=5] [arbeidsmappe=/tmp/nixie-shake]

Hver variant plasseres med egen seed (grupper og IC-er forskyves inntil
±jitter mm; rør, hull, antenne og USB-C står fast). Varianter med
overlapp/klaringsfeil forkastes før ruting. Hver variant rutes to runder, og
den med færrest ukoblede forbindelser kopieres til hardware/. Kjør deretter
`gen_pcb.py finish`.
"""
import concurrent.futures as cf
import json
import os
import re
import shutil
import subprocess
import sys

HW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN = os.path.join(HW, "tools", "gen_pcb.py")


def drc_errors(pcb, workdir):
    out = os.path.join(workdir, "drc.json")
    subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "-o", out, pcb], capture_output=True)
    d = json.load(open(out))
    errs = [v for v in d["violations"] if v["severity"] == "error"
            # J1-fotavtrykket har to interne advarsler (styrehull ↔ egne pads)
            and not (v["type"] == "copper_edge_clearance" and "NPTH pad of J1" in v["items"][0]["description"])]
    return errs


def unrouted(log):
    t = open(log).read()
    m = re.findall(r"final score: [0-9.]+ \((\d+) unrouted and (\d+) violations?\)", t)
    if m:
        return int(m[-1][0]), int(m[-1][1])
    m = re.findall(r"has (\d+) unrouted connection", t) or re.findall(r"\((\d+) unrouted", t)
    return (int(m[-1]), 0) if m else (10**6, 10**6)


def attempt(seed, jitter, base):
    d = os.path.join(base, f"seed{seed:03d}")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    pcb = os.path.join(d, "nixie-clock.kicad_pcb")
    shutil.copy(os.path.join(HW, "nixie-clock.kicad_pro"), os.path.join(d, "nixie-clock.kicad_pro"))
    env = dict(os.environ, NIXIE_PCB=pcb, NIXIE_SEED=str(seed), NIXIE_JITTER=str(jitter), TMPDIR=d)
    run = lambda step, log: subprocess.run([sys.executable, GEN, step], env=env, stdout=open(log, "w"),
                                          stderr=subprocess.STDOUT)
    run("place", os.path.join(d, "place.log"))
    errs = drc_errors(pcb, d)
    if errs:
        return seed, jitter, None, f"forkastet: {len(errs)} DRC-feil ({errs[0]['type']})"
    best = None
    for r in (1, 2):
        log = os.path.join(d, f"route{r}.log")
        run("route", log)
        u, v = unrouted(log)
        if best is None or (u, v) < best[0]:
            best = ((u, v), r)
            shutil.copy(pcb, pcb + ".best")
    shutil.copy(pcb + ".best", pcb)
    (u, v), r = best
    return seed, jitter, (u, v), f"{u} ukoblede, {v} brudd (runde {r})"


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    jmax = float(sys.argv[2]) if len(sys.argv) > 2 else 1.5
    par = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    base = sys.argv[4] if len(sys.argv) > 4 else "/tmp/nixie-shake"
    os.makedirs(base, exist_ok=True)
    # Seed 0 = uristet referanse; resten får stigende jitter
    jobs = [(0, 0.0)] + [(s, round(jmax * (0.4 + 0.6 * s / max(1, n - 1)), 2)) for s in range(1, n)]
    results = []
    with cf.ThreadPoolExecutor(max_workers=par) as ex:
        for seed, jitter, score, msg in ex.map(lambda a: attempt(*a, base), jobs):
            print(f"seed {seed:3d}  jitter {jitter:4.2f} mm  {msg}", flush=True)
            if score is not None:
                results.append((score, seed))
    if not results:
        print("Ingen gyldige varianter.")
        return
    (u, v), seed = min(results)
    src = os.path.join(base, f"seed{seed:03d}")
    shutil.copy(os.path.join(src, "nixie-clock.kicad_pcb"), os.path.join(HW, "nixie-clock.kicad_pcb"))
    shutil.copy(os.path.join(src, "nixie-clock.kicad_pro"), os.path.join(HW, "nixie-clock.kicad_pro"))
    print(f"Beste: seed {seed} med {u} ukoblede og {v} brudd → kopiert til hardware/")


if __name__ == "__main__":
    main()
