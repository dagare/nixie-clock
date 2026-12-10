"""Ruter det som mangler på et kort som allerede er (delvis) rutet, med Freerouting.

Alle eksisterende spor og via-er låses, så Freerouting bare legger til nye. Etter importen låses
alt opp igjen. Nettklassene i DSN-en strammes inn i forhold til gen_pcb.patch_dsn():
  * katodene (N1–N4 og DP-motstandene) får egen klasse, 0,25 mm spor, bare F.Cu/B.Cu
  * anodene og +170V får 0,4 mm spor og 0,8 mm klaring, bare F.Cu/B.Cu
  * HV og Power (forsyningene) bare på F.Cu/B.Cu
GND rutes ikke (flatene og GND-via-ene kobler den).

Kortet lastes og lagres på sin egen plass, aldri via en kopi i en annen mappe: pcbnew skriver
.kicad_pro fra prosjektet ved siden av fila som ble lastet, og en kopi med gammel .kicad_pro
gir tilbake gamle nettklassemønstre (+170V mister HV-klassen). For sikkerhets skyld skrives
nettklassene på nytt med gen_pcb.write_netclasses() til slutt.

  kicad-python tools/rute_mer.py               (fastroute fra PATH, eller FASTROUTE=sti)
  FREEROUTING_JAR=~/.local/share/freerouting/freerouting-2.5.0.jar kicad-python tools/rute_mer.py
  FR_PASSES (100), FR_MAX_TIME (sekunder, bare fastroute), FR_XMX (6g) og JAVA (java; Freerouting 2.5
  krever Java 25) for Java-versjonen."""
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pcbnew  # noqa: E402
import gen_pcb  # noqa: E402

TUBES = ("N1", "N2", "N3", "N4")
DP_RES = ["R%d" % (22 + 3 * t + k) for t in range(1, 5) for k in (1, 2)]   # R26/R27 … R35/R36


def cathode_nets(board):
    nets = set()
    for f in board.GetFootprints():
        if f.GetReference() in TUBES or f.GetReference() in DP_RES:
            for p in f.Pads():
                n = p.GetNetname()
                if n and not n.startswith("/ANODE"):
                    nets.add(n)
    return nets


def split_class(s, name, pred):
    """Fjerner nettene som pred() godtar fra klassen name, og returnerer dem."""
    m = re.search(r"\(class %s (.*?)\n      \(circuit" % re.escape(name), s, re.S)
    toks = re.findall(r'"[^"]*"|\S+', m.group(1))
    out = [t for t in toks if pred(t.strip('"'))]
    s = s[:m.start(1)] + " ".join(t for t in toks if not pred(t.strip('"'))) + s[m.end(1):]
    return s, out


def patch(dsn, board):
    gen_pcb.patch_dsn(dsn, board)   # klasser, via-er, HV/Power bare på ytre lag
    s = open(dsn).read()
    kat = cathode_nets(board)
    s, kats = split_class(s, "kicad_default", lambda n: n in kat)
    s, hv = split_class(s, "HV", lambda n: n.startswith("/ANODE") or n == "+170V")
    anoder = [n for n in hv if n.strip('"').startswith("/ANODE")]
    extra = f"""    (class KATODE {' '.join(kats)}
      (circuit (use_via "Via[0-3]_600:300_um") (use_layer F.Cu B.Cu))
      (rule (width 250) (clearance 200))
    )
    (class ANODE {' '.join(anoder)}
      (circuit (use_via "Via[0-3]_800:400_um") (use_layer F.Cu B.Cu))
      (rule (width 400) (clearance 800))
    )
    (class HV170 +170V
      (circuit (use_via "Via[0-3]_800:400_um") (use_layer F.Cu B.Cu))
      (rule (width 400) (clearance 800))
    )
"""
    i = s.index("    (class GND")
    open(dsn, "w").write(s[:i] + extra + s[i:])
    print(len(kats), "katodenett,", len(anoder), "anodenett")


def add_layer_costs(dsn):
    """Lagkostnadene (gen_pcb.LAYER_COSTS: In1/In2 billige, F/B dyre) som (autoroute_settings ...) i
    structure-delen av DSN-en. fastroute leser dem derfra som Freerouting 1.x; Freerouting 2.x
    avviser hele fila med denne blokken, så den legges bare inn for fastroute."""
    rules = " ".join(
        f"(layer_rule {n} (active on) (preferred_direction {'horizontal' if h else 'vertical'}) "
        f"(preferred_direction_trace_costs {c}) (against_preferred_direction_trace_costs {u}))"
        for n, h, c, u in gen_pcb.LAYER_COSTS)
    block = f"    (autoroute_settings (fanout off) (autoroute on) (postroute on) (vias on) (via_costs 10) {rules})\n"
    s = open(dsn).read()
    i = s.index("    (plane ") if "    (plane " in s else s.index("    (via ")
    open(dsn, "w").write(s[:i] + block + s[i:])


def run_fastroute(exe, dsn, ses):
    """fastroute (Rust-port av Freerouting): samme DSN/SES og valg, uten Java. Den leser ikke
    freerouting.json; lagkostnadene ligger i DSN-en (add_layer_costs)."""
    report = os.path.join(gen_pcb.TMP, "nixie_mer_rapport.json")
    cmd = [exe, "-de", dsn, "-do", ses, "-mp", os.environ.get("FR_PASSES", "100"),
           "--router.autorouter.ignore_net_classes=GND", "--router.scoring.via_costs=10",
           "--report=" + report]
    if os.environ.get("FR_MAX_TIME"):
        cmd.append("--max-time=" + os.environ["FR_MAX_TIME"])
    subprocess.run(cmd, check=True)
    try:
        r = json.load(open(report))
        print("fastroute-rapport:", {k: v for k, v in r.items() if not isinstance(v, (list, dict))})
    except (OSError, ValueError):
        pass


def run_freerouting(jar, dsn, ses):
    home = gen_pcb.freerouting_home()
    # Freerouting 2.5 vil ha en profil-id og versjon i konfigurasjonen, ellers spør den
    cfg_path = os.path.join(home, ".config", "freerouting", "freerouting.json")
    cfg = json.load(open(cfg_path))
    cfg["profile"]["id"] = "6c0f6a4e-1d1e-4c39-9d8e-2b1f2f9a7a11"
    cfg["version"] = "2.5.0"
    json.dump(cfg, open(cfg_path, "w"), indent=2)
    subprocess.run([os.environ.get("JAVA", "java"), "-Xmx" + os.environ.get("FR_XMX", "6g"),
                    "-Duser.home=" + home, "-jar", jar, "-de", dsn, "-do", ses,
                    "--router.autorouter.max_passes=" + os.environ.get("FR_PASSES", "100"),
                    "--gui.enabled=false", "--router.autorouter.ignore_net_classes=GND"], check=True)


def main():
    # fastroute brukes hvis den finnes (FASTROUTE=sti, ellers fra PATH); FREEROUTING_JAR velger Java-versjonen
    jar = os.environ.get("FREEROUTING_JAR")
    fast = None if jar else (os.environ.get("FASTROUTE") or shutil.which("fastroute"))
    if not jar and not fast:
        raise SystemExit("Installer fastroute, eller sett FREEROUTING_JAR=/sti/til/freerouting.jar")
    board = pcbnew.LoadBoard(gen_pcb.PCB)
    for t in board.GetTracks():
        t.SetLocked(True)
    dsn, ses = os.path.join(gen_pcb.TMP, "nixie_mer.dsn"), os.path.join(gen_pcb.TMP, "nixie_mer.ses")
    if not pcbnew.ExportSpecctraDSN(board, dsn):
        raise SystemExit("DSN-eksport feilet")
    patch(dsn, board)
    if os.path.exists(ses):
        os.remove(ses)
    if fast:
        add_layer_costs(dsn)
        run_fastroute(fast, dsn, ses)
    else:
        run_freerouting(jar, dsn, ses)
    if not pcbnew.ImportSpecctraSES(board, ses):
        raise SystemExit("SES-import feilet")
    for t in board.GetTracks():
        t.SetLocked(False)
    board.Save(gen_pcb.PCB)
    gen_pcb.write_netclasses()
    pats = json.load(open(gen_pcb.PRO))["net_settings"]["netclass_patterns"]
    hv = [p["netclass"] for p in pats if p["pattern"] == "+170V"]
    print("Spor/via-er:", len(board.GetTracks()), " +170V i klasse:", hv)


if __name__ == "__main__":
    main()
