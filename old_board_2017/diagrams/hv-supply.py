"""Draws the 170 V supply on the old board (MC34063 + IRFD220).

Reconstructed from photos of the board and of the module it was copied
from ("Power supply by Valentines V2.0"). Values marked "?" are guesses;
measure them before trusting them.

Run: python3 old_board_2017/diagrams/hv-supply.py  (needs schemdraw)
"""
import os
import schemdraw
import schemdraw.elements as elm

OUT = os.path.join(os.path.dirname(__file__), "..", "images", "hv-supply.png")

with schemdraw.Drawing(show=False) as d:
    d.config(fontsize=11, unit=2.0)

    # Slots count from the bottom of each side.
    ic = elm.Ic(
        pins=[
            elm.IcPin(name="SWC", pin="1", side="right", slot="4/4"),
            elm.IcPin(name="SWE", pin="2", side="right", slot="3/4"),
            elm.IcPin(name="CT", pin="3", side="right", slot="2/4"),
            elm.IcPin(name="GND", pin="4", side="right", slot="1/4"),
            elm.IcPin(name="DC", pin="8", side="left", slot="4/4"),
            elm.IcPin(name="Ipk", pin="7", side="left", slot="3/4"),
            elm.IcPin(name="Vcc", pin="6", side="left", slot="2/4"),
            elm.IcPin(name="FB", pin="5", side="left", slot="1/4"),
        ],
        pinspacing=1.0, edgepadH=0.6, w=2.4, botlabel="U11  MC34063",
    )
    d += ic.at((0, 0))

    rail = ic.DC[1] + 2.0
    xl = ic.DC[0] - 0.8        # pin 8 resistor
    xv = ic.DC[0] - 5.0        # pin 6 (Vcc) to the 12 V side of R13/R14
    xs = ic.DC[0] - 1.6        # pin 7 (Ipk) to the other side
    xin = xv - 6.0             # +12 V input

    # --- 12 V rail ------------------------------------------------------
    d += elm.Dot(open=True).at((xin, rail)).label("+12 V", loc="left")
    d += elm.Capacitor(polar=True).at((xin + 1.2, rail)).down().label("C4 220 µF\n35 V", loc="bottom")
    d += elm.Ground()
    d += elm.Capacitor().at((xin + 3.8, rail)).down().label("0.1 µF", loc="bottom")
    d += elm.Ground()
    for x in (xin + 1.2, xin + 3.8, xv, xs, xl):
        d += elm.Dot().at((x, rail))
    # Current sense between the 12 V side and pins 7, 8, 1 and L1.
    d += elm.Line().at((xin, rail)).tox(xv)
    d += elm.Resistor().at((xv, rail)).tox(xs).label("R13 ∥ R14  0.3 Ω\n(4 × 1R2)", loc="top")

    d += elm.Line().at(ic.DC).tox(xl)
    d += elm.Resistor().up().toy(rail).label("300 Ω", loc="bottom")
    d += elm.Line().at(ic.Ipk).tox(xs)
    d += elm.Line().toy(rail)
    d += elm.Line().at(ic.Vcc).tox(xv)
    d += elm.Line().toy(rail)

    xr = ic.SWC[0] + 0.8
    d += elm.Line().at(ic.SWC).tox(xr)
    d += elm.Line().toy(rail).dot()

    # --- timing cap and ground -------------------------------------------
    d += elm.Line().at(ic.CT).right(1.6)
    d += elm.Capacitor().down().label("680 pF\n(disc 681 2KV,\nno ref)", loc="bottom")
    d += elm.Ground()
    d += elm.Line().at(ic.GND).right(0.4)
    d += elm.Ground()

    # --- gate drive -------------------------------------------------------
    swe = (ic.SWE[0] + 3.4, ic.SWE[1])
    d += elm.Line().at(ic.SWE).to(swe)
    d += elm.Dot().at(swe)
    n2 = (swe[0], swe[1] - 1.6)
    d += elm.Line().at(swe).to(n2)
    d += elm.Dot().at(n2)
    d += elm.Resistor().at(n2).down().label("R15\n1 kΩ", loc="bottom")
    d += elm.Ground()
    q2 = elm.BjtPnp(circle=True).flip().anchor("base").at((n2[0] + 2.6, n2[1])).label("Q2\nMPSA55", loc="right")
    d += q2
    d += elm.Line().at(n2).to(q2.base)
    d += elm.Ground().at(q2.collector)
    gate = (q2.emitter[0], swe[1])
    d += elm.Line().at(q2.emitter).to(gate)
    d += elm.Diode().at(swe).to(gate).label("D2 1N914", loc="top")
    d += elm.Dot().at(gate)

    # --- power stage ------------------------------------------------------
    q1 = elm.NFet(bulk=False).reverse().anchor("gate").at((gate[0] + 1.4, gate[1])).label("Q1\nIRFD220", loc="right")
    d += q1
    d += elm.Line().at(gate).to(q1.gate)
    d += elm.Ground().at(q1.source)
    drain = (q1.drain[0], q1.drain[1] + 0.8)
    d += elm.Line().at(q1.drain).to(drain)
    d += elm.Dot().at(drain)
    d += elm.Inductor2().at(drain).up().toy(rail).label("L1\n220 µH", loc="bottom")
    d += elm.Line().at((xs, rail)).tox(drain[0])

    hv = (drain[0] + 3.4, drain[1])
    d += elm.Diode().at(drain).to(hv).label("D1 MUR160\n600 V 1 A", loc="bottom")
    d += elm.Dot().at(hv)
    d += elm.Capacitor(polar=True).at(hv).down().label("4.7 µF?\n250 V", loc="bottom")
    d += elm.Ground()
    d += elm.Dot().at((hv[0] + 2.2, hv[1]))
    d += elm.Capacitor().at((hv[0] + 2.2, hv[1])).down().label("C3 10 nF\n2 kV", loc="bottom")
    d += elm.Ground()
    xd = hv[0] + 4.6
    d += elm.Line().at(hv).tox(xd + 2.0)
    d += elm.Dot(open=True).label("+170 V\nto anodes", loc="right")

    # --- feedback divider to pin 5 ----------------------------------------
    d += elm.Dot().at((xd, hv[1]))
    d += elm.Resistor().at((xd, hv[1])).down().label("R16 473 kΩ\n220k+33k+220k", loc="bottom")
    fbn = d.here
    d += elm.Dot()
    d += elm.Resistor().down().label("R17 13.7 kΩ\n6.8k+130+6.8k", loc="top")
    d += elm.Ground()
    # R18 + RV1 in parallel with R17
    xb = xd + 3.2
    d += elm.Line().at((xd + 1.0, fbn[1])).tox(xb)
    d += elm.Resistor().down().label("R18 4 kΩ\n2k+2k", loc="bottom")
    d += elm.Potentiometer().down().label("RV1 20 kΩ\n(W203)", loc="bottom")
    d += elm.Ground()

    low = ic.FB[1] - 4.5
    xf = ic.FB[0] - 0.8
    d += elm.Dot().at((xd + 1.0, fbn[1]))
    d += elm.Line().at(fbn).right(1.0)
    d += elm.Line().toy(low)
    d += elm.Line().tox(xf)
    d += elm.Line().toy(ic.FB)
    d += elm.Line().tox(ic.FB)
    d += elm.Label().at((xf - 0.1, low - 0.4)).label("FB = 1.25 V at 170 V out", loc="right", fontsize=10)

    d.save(OUT, dpi=140)
print("wrote", OUT)
