"""NodeMCU v2 and XIAO ESP32-C6 pinouts side by side, with the pins the 2017 board uses.

Both boards are drawn from above. The NodeMCU has its antenna at the top; the XIAO is turned 180
degrees (USB-C at the bottom), as it sits on the perfboard. The colours match the perfboard
drawing (perfboard.py). The table in the middle gives the XIAO pin that takes over each job;
SER, RCK and SRCK go through the 74HCT04 on the perfboard.

    python3 pinout.py   # writes ../images/pinout-nodemcu-xiao.png
"""

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "images", "pinout-nodemcu-xiao.png")

# NodeMCU v2 (Amica), top view, antenna up: (name, GPIO / note)
NODE_L = [("A0", "ADC"), ("RSV", ""), ("RSV", ""), ("SD3", "10"), ("SD2", "9"), ("SD1", "8"), ("CMD", "11"),
          ("SD0", "7"), ("CLK", "6"), ("GND", ""), ("3V3", ""), ("EN", ""), ("RST", ""), ("GND", ""), ("VIN", "5 V")]
NODE_R = [("D0", "16"), ("D1", "5"), ("D2", "4"), ("D3", "0"), ("D4", "2"), ("3V3", ""), ("GND", ""), ("D5", "14"),
          ("D6", "12"), ("D7", "13"), ("D8", "15"), ("RX", "3"), ("TX", "1"), ("GND", ""), ("3V3", "")]
# XIAO ESP32-C6, top view, USB-C up
XIAO_L = [("D0", "0"), ("D1", "1"), ("D2", "2"), ("D3", "21"), ("D4", "22"), ("D5", "23"), ("D6", "16")]
XIAO_R = [("5V", ""), ("GND", ""), ("3V3", ""), ("D10", "18"), ("D9", "20"), ("D8", "19"), ("D7", "17")]

# (NodeMCU pin, XIAO pin, label, colour, through the 74HCT04)
LINKS = [
    ("D0", "D6", "HOUR button + RTC SQW", "#2ca02c", False),
    ("D1", "D5", "RTC SCL", "#17becf", False),
    ("D2", "D4", "RTC SDA", "#1f77b4", False),
    ("D4", "D2", "MIN button", "#8fbc1f", False),
    ("D6", "D8", "SER (data)", "#9467bd", True),
    ("D7", "D9", "RCK (latch)", "#e377c2", True),
    ("D8", "D10", "SRCK (clock)", "#8c564b", True),
]
POWER = {"VIN": "#c0392b", "5V": "#c0392b", "3V3": "#e67e22", "GND": "#222222"}

PITCH = 1.0


def board(ax, x, y_top, w, left, right, title, sub, color, antenna):
    n = max(len(left), len(right))
    h = n * PITCH + 1.6
    ax.add_patch(FancyBboxPatch((x, y_top - h), w, h, boxstyle="round,pad=0.05,rounding_size=0.3",
                                fc=color, ec="#333", lw=1.2, zorder=1))
    if antenna == "pcb":
        ax.add_patch(Rectangle((x + w * 0.2, y_top - 0.9), w * 0.6, 0.7, fc="#d4ac0d", ec="#7d6608", zorder=2))
        ax.text(x + w / 2, y_top - 0.55, "antenna", ha="center", va="center", fontsize=7, zorder=3)
    elif antenna == "usb":
        ax.add_patch(Rectangle((x + w * 0.32, y_top - 0.2), w * 0.36, 0.8, fc="#bdc3c7", ec="#555", zorder=2))
        ax.text(x + w / 2, y_top + 0.2, "USB-C", ha="center", va="center", fontsize=7, zorder=3)
    else:  # USB-C at the bottom
        yb = y_top - h
        ax.add_patch(Rectangle((x + w * 0.32, yb - 0.6), w * 0.36, 0.8, fc="#bdc3c7", ec="#555", zorder=2))
        ax.text(x + w / 2, yb - 0.2, "USB-C", ha="center", va="center", fontsize=7, zorder=3)
    ax.text(x + w / 2, y_top + 1.6, title, ha="center", va="center", fontsize=14, fontweight="bold", zorder=3)
    ax.text(x + w / 2, y_top + 1.0, sub, ha="center", va="center", fontsize=9, color="#444", zorder=3)
    pos = {}
    for side, pins in (("L", left), ("R", right)):
        px = x + 0.45 if side == "L" else x + w - 0.45
        for i, (name, gpio) in enumerate(pins):
            py = y_top - 1.3 - i * PITCH
            ax.add_patch(plt.Circle((px, py), 0.22, fc="#f1c40f", ec="#7d6608", lw=1, zorder=4))
            pos.setdefault(name, []).append((px, py, side))
            inner = px + (0.45 if side == "L" else -0.45)
            ax.text(inner, py, name, ha="left" if side == "L" else "right", va="center", fontsize=9,
                    color="white", fontweight="bold", zorder=5)
            if gpio:
                outer = px - 0.5 if side == "L" else px + 0.5
                lab = gpio if not gpio.isdigit() else f"GPIO{gpio}"
                ax.text(outer, py, lab, ha="right" if side == "L" else "left", va="center", fontsize=7.5,
                        color="#555", zorder=5)
    return pos


def main():
    fig, ax = plt.subplots(figsize=(13, 9.5))
    node = board(ax, 0, 16, 5.2, NODE_L, NODE_R, "NodeMCU v2", "ESP8266, on the 2017 board", "#1f3a5f", "pcb")
    # Turned 180 degrees: the columns swap sides and run the other way.
    xiao = board(ax, 18, 16, 4.2, XIAO_R[::-1], XIAO_L[::-1], "XIAO ESP32-C6",
                 "the replacement, turned 180° as on the perfboard", "#2e7d32", "usb_bottom")

    def ring(pts, color, lw=2.4):
        for (x, y, _) in pts:
            ax.add_patch(plt.Circle((x, y), 0.31, fc="none", ec=color, lw=lw, zorder=6))

    for pos in (node, xiao):
        for name, pts in pos.items():
            if name in POWER:
                if pos is node and name == "3V3":
                    pts = [p for p in pts if p[2] == "R"][:1]  # only the one by D4 has a trace
                ring(pts, POWER[name])

    # Table in the middle: NodeMCU pin -> job -> XIAO pin, same colours as the rings.
    tx, ty = 8.2, 15.0
    ax.text(tx, ty + 0.9, "NodeMCU", fontsize=10, fontweight="bold", ha="center")
    ax.text(tx + 3.3, ty + 0.9, "does", fontsize=10, fontweight="bold", ha="center")
    ax.text(tx + 6.6, ty + 0.9, "XIAO", fontsize=10, fontweight="bold", ha="center")
    rows = [(n, lab + (" *" if inv else ""), x, c) for (n, x, lab, c, inv) in LINKS] + [
        ("VIN", "5 V (via 1N5819)", "5V", POWER["VIN"]),
        ("3V3 †", "3.3 V to RTC + buttons", "3V3", POWER["3V3"]),
        ("GND", "ground", "GND", POWER["GND"]),
    ]
    for i, (n, lab, x, c) in enumerate(rows):
        y = ty - i * 1.05
        ax.add_patch(FancyBboxPatch((tx - 1.0, y - 0.4), 8.6, 0.8, boxstyle="round,pad=0.02,rounding_size=0.2",
                                    fc=c, ec="none", alpha=0.15, zorder=1))
        ax.text(tx, y, n, ha="center", va="center", fontsize=11, fontweight="bold", color=c)
        ax.text(tx + 3.3, y, lab, ha="center", va="center", fontsize=9, color="#222")
        ax.text(tx + 6.6, y, x, ha="center", va="center", fontsize=11, fontweight="bold", color=c)
    for (n, x, _, c, _) in LINKS:
        ring([p for p in node[n] if p[2] == "R"], c, 2.8)
        ring(xiao[x], c, 2.8)

    ax.text(tx + 3.3, ty - len(rows) * 1.05 - 0.1,
            "* through the 74HCT04 (3.3 V → 5 V),\n   arrives inverted at the drivers\n"
            "† the right-hand 3V3 next to D4: the only\n   3V3 pin with a trace on the board",
            ha="center", va="top", fontsize=8.5, color="#444")
    ax.text(0, -1.6,
            "Both boards seen from above. The XIAO is turned 180° (USB-C down) as it sits on the perfboard, "
            "see perfboard-adapter.png.\n"
            "NodeMCU pins without a ring are not used by the 2017 board. XIAO D0, D1, D3 and D7 are free.",
            fontsize=8.5, va="top", color="#333")

    ax.set_xlim(-2.4, 24.6)
    ax.set_ylim(-3.0, 18.3)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.savefig(OUT, dpi=130, bbox_inches="tight", facecolor="white")
    print("wrote", os.path.normpath(OUT))


if __name__ == "__main__":
    main()
