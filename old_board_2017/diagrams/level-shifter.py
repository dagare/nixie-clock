"""U13 on the old board: 3.3 V -> 5 V for the TPIC6B595 chain.

Traced from the photo of the bare board (images/bare-front.jpg): U13 is a hex
gate in SOIC-14 with the 7404 / 7414 pinout (1A 1Y 2A 2Y 3A 3Y GND | 4Y 4A 5Y
5A 6Y 6A VCC). Only gates 4–6 are used:

    D8 -> pin 13 (6A)   pin 12 (6Y) -> via -> drivers
    D7 -> pin 11 (5A)   pin 10 (5Y) -> via -> drivers
    D6 -> pin  9 (4A)   pin  8 (4Y) -> via -> drivers

Inputs 1A, 2A and 3A are joined together on the board; 1Y, 2Y and 3Y are free.
Which output goes to SER, SRCK and RCK is not traced yet.

Run: python old_board_2017/diagrams/level-shifter.py  (needs schemdraw)
"""
import os
import schemdraw
import schemdraw.elements as elm

OUT = os.path.join(os.path.dirname(__file__), "..", "images", "level-shifter.png")

with schemdraw.Drawing(show=False) as d:
    d.config(fontsize=10, unit=2.0)

    u1 = elm.Ic(
        pins=[elm.IcPin(name=n, side="right", slot=f"{3 - i}/3", anchorname=f"o{i}")
              for i, n in enumerate(["D8 (GPIO15)", "D7 (GPIO13)", "D6 (GPIO12)"])],
        pinspacing=1.0, w=3.0, botlabel="U1  NodeMCU (3.3 V)", lblsize=11)
    d += u1.at((0, 0)).theta(0)

    ic = elm.Ic(
        pins=[
            elm.IcPin(name="1A", pin="1", side="left", slot="7/7", anchorname="a1"),
            elm.IcPin(name="2A", pin="3", side="left", slot="6/7", anchorname="a2"),
            elm.IcPin(name="3A", pin="5", side="left", slot="5/7", anchorname="a3"),
            elm.IcPin(name="6A", pin="13", side="left", slot="4/7", anchorname="a6"),
            elm.IcPin(name="5A", pin="11", side="left", slot="3/7", anchorname="a5"),
            elm.IcPin(name="4A", pin="9", side="left", slot="2/7", anchorname="a4"),
            elm.IcPin(name="GND", pin="7", side="left", slot="1/7", anchorname="gnd"),
            elm.IcPin(name="VCC", pin="14", side="right", slot="7/7", anchorname="vcc"),
            elm.IcPin(name="1Y", pin="2", side="right", slot="6/7", anchorname="y1"),
            elm.IcPin(name="6Y", pin="12", side="right", slot="4/7", anchorname="y6"),
            elm.IcPin(name="5Y", pin="10", side="right", slot="3/7", anchorname="y5"),
            elm.IcPin(name="4Y", pin="8", side="right", slot="2/7", anchorname="y4"),
        ],
        pinspacing=1.0, w=2.6, botlabel="U13  hex gate, 7404 pinout (SOIC-14)\n74HCT04 / 74AHCT04?", lblsize=11)
    d += ic.anchor("a6").at((u1.o0[0] + 5.0, u1.o0[1])).theta(0)

    # U1 -> inputs, straight across.
    for o, a in (("o0", "a6"), ("o1", "a5"), ("o2", "a4")):
        d += elm.Line().at(getattr(u1, o)).tox(getattr(ic, a)[0] - 1.2)
        d += elm.Line().toy(getattr(ic, a)[1])
        d += elm.Line().tox(getattr(ic, a)[0])

    # 1A, 2A, 3A joined (found on the board), shown tied to the VCC wire: check which rail.
    jx = ic.a1[0] - 0.6
    for a in ("a1", "a2", "a3"):
        d += elm.Line().at(getattr(ic, a)).tox(jx)
        if a != "a1":
            d += elm.Dot()
    d += elm.Line().at((jx, ic.a1[1])).toy(ic.a3[1])
    d += elm.Line().at((jx, ic.a1[1])).up(1.4)
    d += elm.Dot()
    top = ic.a1[1] + 1.4
    d += elm.Label().at((jx - 0.2, ic.a1[1] + 0.7)).label("joined:\n5 V or GND?", loc="left", fontsize=9)

    # 5 V rail across the top to VCC.
    d += elm.Line().at((jx, top)).tox(ic.vcc[0] + 0.8)
    d += elm.Line().toy(ic.vcc[1])
    d += elm.Line().tox(ic.vcc[0])
    d += elm.Line().at((jx, top)).left(1.2)
    d += elm.Dot(open=True).label("+5 V", loc="left")

    d += elm.Line().at(ic.gnd).left(0.6)
    d += elm.Ground()

    d += elm.Line().at(ic.y1).right(0.6)
    d += elm.NoConnect()
    d += elm.Label().at((ic.y1[0] + 0.9, ic.y1[1])).label("1Y, 2Y, 3Y free", loc="right", fontsize=9)

    for y, txt in (("y6", "via → drivers"), ("y5", "via → drivers"), ("y4", "via → drivers")):
        d += elm.Line().at(getattr(ic, y)).right(2.4)
        d += elm.Dot(open=True).label(txt, loc="right")

    d += elm.Label().at((u1.o2[0] - 3.0, ic.gnd[1] - 3.0)).label(
        "Traced from the photo of the bare board. Three signals only: SER, SRCK and RCK.\n"
        "G and SRCLR of the TPIC6B595s are then fixed on the board (R19–R26 by the drivers?).\n"
        "A 7404-type gate inverts: the firmware must send inverted data and clocks.\n"
        "On the built board U13 was replaced by a DIP-14 with wires: its marking tells the real part.",
        loc="right", halign="left", fontsize=10)

    d.save(OUT, dpi=140)
print("wrote", OUT)
