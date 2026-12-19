"""Draws the two measurement dividers on the main board.

* 170 V sense: 2 MΩ from R12's 170 V end, 22 kΩ ∥ 100 nF to GND (C14 minus), midpoint to the empty
  A0 socket pin (1A), on the perfboard to XIAO D0.
* 12 V sense: 82 kΩ from 12 V, 8.2 kΩ ∥ 100 nF to GND, midpoint to the empty RSV socket pin (1B),
  on the perfboard to XIAO D1.

Run: python3 old_board_2017/diagrams/sense-dividers.py  (needs schemdraw)
"""
import os
import schemdraw
import schemdraw.elements as elm

OUT = os.path.join(os.path.dirname(__file__), "..", "images", "sense-dividers.png")


def divider(d, x, title, top, r_top, r_bot, out, note):
    """Top resistor down to the midpoint; bottom resistor and 100 nF from there to GND; output left."""
    d += elm.Label().at((x + 1.5, 1.9)).label(title, fontsize=13, halign="center")
    d += elm.Dot(open=True).at((x, 0)).label(top, loc="top")
    d += elm.Resistor().down(2.4).label(r_top, loc="bottom")
    mid = d.here
    d += elm.Dot()
    d += elm.Line().right(2.2)
    n1 = d.here
    d += elm.Dot()
    d += elm.Resistor().down(2.4).label(r_bot, loc="top")
    g1 = d.here
    d += elm.Line().at(n1).right(2.0)
    d += elm.Capacitor().down(2.4).label("100 nF\n(104)", loc="bottom")
    d += elm.Line().to(g1)
    d += elm.Dot().at(g1)
    d += elm.Ground().at(g1)
    d += elm.Line().at(mid).left(2.0)
    d += elm.Dot(open=True).label(out, loc="left")
    d += elm.Label().at((x + 1.5, -6.4)).label(note, fontsize=9.5, halign="center")


with schemdraw.Drawing(show=False) as d:
    d.config(fontsize=11, unit=2.0)

    divider(d, 0, "170 V sense", "R12, the 170 V end\n(not the anode end)",
            "2 MΩ\nred black green", "22 kΩ\nred red orange",
            "socket A0 (1A)\n→ XIAO D0", "170 V → 1.95 V\nGND at C14 minus")
    divider(d, 10.5, "12 V sense", "+12 V", "82 kΩ\ngrey red orange", "8.2 kΩ\ngrey red red",
            "socket RSV (1B)\n→ XIAO D1", "11.6 V → 1.05 V")

    d.save(OUT, dpi=150)
print("wrote", os.path.normpath(OUT))
