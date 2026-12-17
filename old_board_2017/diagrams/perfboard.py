"""Perfboard adapter: XIAO ESP32-C6 + SN74HCT04N in place of the NodeMCU on the 2017 board.

Draws old_board_2017/images/perfboard-adapter.png: the component side and the solder side (mirrored).
Holes are named column number + row letter, e.g. 3A.

Placement: the NodeMCU headers in columns 1 and 10 (rows A..O, 9 holes = 22.86 mm apart), the XIAO
turned 180 degrees (USB-C down) from 3A to 9G, the 74HCT04 from 4I to 7O with the notch down, and the
100 nF ceramic in 2N-2O next to GND and VIN. XIAO D6, D5, D4, D3, D2 sit right next to NodeMCU D0, D1,
D2, D3, D4, so those are solder bridges. 3.3 V goes to the right header's 3V3 next to D4 (10F): that
is the only 3V3 pin with a trace to the RTC and the buttons.

    python3 old_board_2017/diagrams/perfboard.py      (needs matplotlib)
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

OUT = Path(__file__).resolve().parent.parent / "images" / "perfboard-adapter.png"
COLS, ROWS = 12, 17
ROW = "ABCDEFGHIJKLMNOPQRSTUVWX"

# --- placement (component side), holes as (column, row) with row A = 1 ----------------------------
# NodeMCU headers in columns 1 and 10 (9 holes apart, 22.86 mm), rows A..O.
# Column 1 = NodeMCU pins 16-30 (A0 at the top), column 10 = pins 15-1 (D0 at the top).
LEFT = ["A0", "RSV", "RSV", "SD3", "SD2", "SD1", "CMD", "SD0", "CLK", "GND", "3V3", "EN", "RST", "GND", "VIN"]
RIGHT = ["D0", "D1", "D2", "D3", "D4", "3V3", "GND", "D5", "D6", "D7", "D8", "RX", "TX", "GND", "3V3"]
HL, HR, H0 = 1, 10, 1
USED_L = {"GND", "VIN", "A0"}  # A0: the 170 V divider, wired to the empty A0 socket pin
USED_R = {"D0", "D1", "D2", "D4", "D6", "D7", "D8", "GND", "3V3"}  # 3V3: only the one by D4
# XIAO ESP32-C6 turned 180 degrees (USB-C down): 3A upper left, 9G lower right.
XL = ["D7", "D8", "D9", "D10", "3V3", "GND", "5V"]
XR = ["D6", "D5", "D4", "D3", "D2", "D1", "D0"]
XCL, XCR, X0 = 3, 9, 1
USED_X = {"D8", "D9", "D10", "3V3", "GND", "5V", "D6", "D5", "D4", "D3", "D2", "D0"}
# SN74HCT04N from 4I to 7O, notch down: pin 1 bottom right (7O), pins 1-7 up column 7,
# pins 8-14 down column 4 (pin 14 = 4O, next to the VIN row).
DL, DR, D0 = 4, 7, 9


def hdr(name, side="R", nth=0):
    names = RIGHT if side == "R" else LEFT
    idx = [i for i, n in enumerate(names) if n == name][nth]
    return (HR if side == "R" else HL, H0 + idx)


def xiao(name):
    if name in XL:
        return (XCL, X0 + XL.index(name))
    return (XCR, X0 + XR.index(name))


def ic(pin):
    return (DR, D0 + 7 - pin) if pin <= 7 else (DL, D0 + pin - 8)


DIODE_K, DIODE_A = (3, 9), (3, 13)          # 1N5819 lying in column 3: band (K) in 3I, anode in 3M
CAP = [(2, 14), (2, 15)]                    # 100 nF ceramic in 2N (GND) and 2O (VIN)

RED, DRED, BLACK, ORANGE = "#d62728", "#8b0000", "#222222", "#ff7f0e"
# --- wires on the solder side: (net, colour, points in component-side grid coordinates) -----------
# Points on half holes run between the pads.
WIRES = [
    ("GND", BLACK, [xiao("GND"), (2.5, 6.5), (2.5, 9.5), hdr("GND", "L", 0)]),
    ("GND", BLACK, [ic(7), (7.5, 8.5), (9.5, 8.5), hdr("GND", "R", 0)]),
    ("3V3", ORANGE, [xiao("3V3"), (3.5, 5.5), (9.5, 5.5), hdr("3V3", "R")]),
    ("VIN 5 V (unused inputs)", RED, [ic(9), (3.5, 10.5), (3.5, 12.5), DIODE_A]),
    ("VIN 5 V (unused inputs)", RED, [ic(11), (3.5, 12.5)]),
    # 170 V divider (2 MΩ / 22 kΩ on the main board) comes in on the empty A0 socket pin.
    ("170 V sense (A0 -> D0)", "#e6ab02", [hdr("A0", "L"), (1.5, 1.5), (8.5, 1.5), (8.5, 6.5), xiao("D0")]),
    ("SER", "#9467bd", [xiao("D8"), (6, 2), (6, 11), ic(5)]),
    ("RCK", "#e377c2", [xiao("D9"), (5.5, 3), (5.5, 13), ic(3)]),
    ("SRCK", "#8c564b", [xiao("D10"), (5, 4), (5, 15), ic(1)]),
    ("SER inverted", "#9467bd", [ic(6), (8, 10), (8, 9), hdr("D6")]),
    ("RCK inverted", "#e377c2", [ic(4), (8.5, 12), (8.5, 10), hdr("D7")]),
    ("SRCK inverted", "#8c564b", [ic(2), (9, 14), (9, 11), hdr("D8")]),
]
# Solder bridges between neighbouring holes: (a, b, what).
BRIDGES = [
    (xiao("D6"), hdr("D0"), "HOUR + SQW"),
    (xiao("D5"), hdr("D1"), "SCL"),
    (xiao("D4"), hdr("D2"), "SDA"),
    (xiao("D3"), hdr("D3"), "D3 (not used, harmless)"),
    (xiao("D2"), hdr("D4"), "MIN"),
    (xiao("5V"), (3, 8), "5V"), ((3, 8), DIODE_K, "5V"),
    (CAP[0], hdr("GND", "L", 1), "GND"),
    (hdr("VIN", "L"), CAP[1], "VIN"), (CAP[1], (3, 15), "VIN"), ((3, 15), ic(14), "VIN"),
    (DIODE_A, (3, 14), "VIN"), ((3, 14), (3, 15), "VIN"),
    (ic(13), ic(14), "unused input 13 -> VIN"),
]


def hole(p):
    return f"{int(p[0])}{ROW[int(p[1]) - 1]}"


TABLE = [
    ("NodeMCU pin", "goes to", "what"),
    ("A0 (1A)", "XIAO D0 (GPIO0, ADC)", "170 V sense: 2 MΩ / 22 kΩ on the main board"),
    ("D0 (10A)", "XIAO D6 (bridge)", "HOUR button, RTC SQW"),
    ("D1 (10B)", "XIAO D5 (bridge)", "SCL (RTC)"),
    ("D2 (10C)", "XIAO D4 (bridge)", "SDA (RTC)"),
    ("D4 (10E)", "XIAO D2 (bridge)", "MIN button"),
    ("3V3 (10F)", "XIAO 3V3", "feeds the RTC and the buttons"),
    ("GND (10G)", "74HCT04 pin 7", "ground"),
    ("D6 (10I)", "74HCT04 pin 6  (pin 5 <- XIAO D8)", "SER, inverted"),
    ("D7 (10J)", "74HCT04 pin 4  (pin 3 <- XIAO D9)", "RCK, inverted"),
    ("D8 (10K)", "74HCT04 pin 2  (pin 1 <- XIAO D10)", "SRCK, inverted"),
    ("GND (1J)", "XIAO GND", "ground"),
    ("GND (1N)", "100 nF (2N)", "decoupling"),
    ("VIN (1O)", "100 nF (2O), 74HCT04 pin 14, 1N5819 anode (3M)", "5 V from the 7805"),
    ("", "1N5819 cathode (3I) -> XIAO 5V (3G)", "stops USB feeding the clock"),
    ("", "74HCT04 pins 9, 11, 13 -> VIN", "unused inputs"),
]


def mx(p, mirror):
    return (COLS + 1 - p[0], p[1]) if mirror else p


def board(ax, title, mirror):
    ax.set_xlim(-2.4, COLS + 2.6)
    ax.set_ylim(ROWS + 1.4, -1.4)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(title, fontsize=14, fontweight="bold", pad=8)
    ax.add_patch(FancyBboxPatch((0.35, 0.35), COLS + 0.3, ROWS + 0.3, boxstyle="round,pad=0,rounding_size=0.4",
                                fc="#c8793d", ec="#7a4a22", lw=1.5, zorder=0))
    for c in range(1, COLS + 1):
        for r in range(1, ROWS + 1):
            ax.add_patch(Circle(mx((c, r), mirror), 0.27, fc="#e8b27c", ec="#9b5f2c", lw=0.6, zorder=1))
            ax.add_patch(Circle(mx((c, r), mirror), 0.1, fc="#3b2a1a", zorder=1))
    for c in range(1, COLS + 1):
        x, _ = mx((c, 0), mirror)
        ax.text(x, -0.05, str(c), ha="center", va="center", fontsize=8, color="#444")
    for r in range(1, ROWS + 1):
        ax.text(-1.9 if not mirror else COLS + 1.9, r, ROW[r - 1], ha="center", va="center", fontsize=8,
                color="#444")


def pad(ax, p, mirror, color="#c0c0c0", square=False):
    x, y = mx(p, mirror)
    if square:
        ax.add_patch(Rectangle((x - 0.32, y - 0.32), 0.64, 0.64, fc=color, ec="#333", lw=0.8, zorder=3))
    else:
        ax.add_patch(Circle((x, y), 0.32, fc=color, ec="#333", lw=0.8, zorder=3))


def label(ax, x, y, text, ha, size=8.5, bold=False, color="#111"):
    ax.text(x, y, text, ha=ha, va="center", fontsize=size, fontweight="bold" if bold else "normal", color=color,
            zorder=6, bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.85))


def header_pads(ax, mirror):
    for col, names, used in ((HL, LEFT, USED_L), (HR, RIGHT, USED_R)):
        for i, n in enumerate(names):
            on = n in used and not (col == HR and n == "3V3" and i != RIGHT.index("3V3"))
            pad(ax, (col, H0 + i), mirror, color="#ffd34d" if on else "#d8d8d8")
            x, y = mx((col, H0 + i), mirror)
            if col == HL:
                lx = x + (1.55 if mirror else -1.55)
            else:
                lx = x + (-0.55 if mirror else 0.55)
            ha = "right" if (col == HL) != mirror else "left"
            label(ax, lx, y, n, ha, bold=on, color="#111" if on else "#666")


def component_side(ax):
    board(ax, "Component side (as seen when plugged in)", False)
    for col in (HL, HR):
        ax.add_patch(Rectangle((col - 0.5, H0 - 0.5), 1, 15, fc="none", ec="#111", lw=1.2, ls="--", zorder=2))
    header_pads(ax, False)
    # 74HCT04, notch down (pin 1 bottom right).
    ax.add_patch(Rectangle((DL + 0.35, D0 - 0.8), DR - DL - 0.7, 7.6, fc="#222", ec="#000", zorder=3))
    ax.add_patch(Circle(((DL + DR) / 2, D0 + 6.8), 0.35, fc="#c8793d", ec="#000", zorder=4))
    ax.text((DL + DR) / 2, D0 + 3.2, "SN74HCT04N", ha="center", va="center", fontsize=8, color="white",
            rotation=90, zorder=6)
    for p in range(1, 15):
        pad(ax, ic(p), False, square=(p == 1))
        x, y = ic(p)
        ax.text(x + (0.42 if x == DL else -0.42), y, str(p), ha="left" if x == DL else "right", va="center",
                fontsize=7, color="white", zorder=6)
    label(ax, (DL + DR) / 2, D0 + 7.6, "pin 1 = 7O, notch down", "center", size=7)
    # XIAO, turned 180 degrees.
    ax.add_patch(FancyBboxPatch((XCL - 0.45, X0 - 1.0), XCR - XCL + 0.9, 8.0,
                                boxstyle="round,pad=0,rounding_size=0.5", fc="#1d1d1d", ec="#000", lw=1, zorder=3,
                                alpha=0.93))
    ax.text((XCL + XCR) / 2, X0 + 2.6, "XIAO\nESP32-C6\n(turned 180°)", ha="center", va="center", fontsize=9.5,
            color="white", fontweight="bold", zorder=6)
    for names, col, ha, dx in ((XL, XCL, "left", 0.45), (XR, XCR, "right", -0.45)):
        for i, n in enumerate(names):
            pad(ax, (col, X0 + i), False, color="#e0c060" if n in USED_X else "#8a7a40")
            ax.text(col + dx, X0 + i, n, ha=ha, va="center", fontsize=7.5, color="white", zorder=6)
    ax.add_patch(Rectangle((5.0, X0 + 6.3), 2.0, 1.4, fc="#b8b8b8", ec="#555", zorder=7, alpha=0.95))
    ax.text(6, X0 + 7.0, "USB-C", ha="center", va="center", fontsize=7, color="#222", zorder=8)
    # Diode lying in column 3, band (cathode) at the top.
    pad(ax, DIODE_K, False)
    pad(ax, DIODE_A, False)
    x = DIODE_K[0]
    ax.plot([x, x], [DIODE_K[1], DIODE_A[1]], color="#999", lw=1.5, zorder=4)
    ax.add_patch(Rectangle((x - 0.32, DIODE_K[1] + 0.9), 0.64, 2.2, fc="#111", ec="#000", zorder=5))
    ax.add_patch(Rectangle((x - 0.32, DIODE_K[1] + 0.9), 0.64, 0.35, fc="#ddd", ec="#000", zorder=6))
    label(ax, 1.9, DIODE_K[1] + 2.0, "1N5819\nband up\n(K 3I,\nA 3M)", "center", size=6.5)
    # 100 nF ceramic.
    for p in CAP:
        pad(ax, p, False)
    ax.add_patch(FancyBboxPatch((CAP[0][0] - 0.4, CAP[0][1] - 0.35), 0.8, 1.7,
                                boxstyle="round,pad=0,rounding_size=0.35", fc="#e8a33a", ec="#8a5a10", zorder=4))
    label(ax, CAP[0][0] + 0.1, CAP[1][1] + 1.0, "100 nF (104)", "center", size=7)


def solder_side(ax):
    board(ax, "Solder side (mirrored): wires and bridges", True)
    header_pads(ax, True)
    for n in XL + XR:
        p = xiao(n)
        pad(ax, p, True, color="#e0c060" if n in USED_X else "#8a7a40")
        x, y = mx(p, True)
        ax.text(x + (0.4 if p[0] == XCL else -0.4), y - 0.42, n, ha="left" if p[0] == XCL else "right",
                va="center", fontsize=6.5, color="#5a3d00", zorder=6)
    for p in range(1, 15):
        pad(ax, ic(p), True, square=(p == 1))
        x, y = mx(ic(p), True)
        ax.text(x, y, str(p), ha="center", va="center", fontsize=6, zorder=7)
    for p in (DIODE_A, DIODE_K, *CAP):
        pad(ax, p, True)
    for p, t in ((DIODE_K, "K"), (DIODE_A, "A")):
        x, y = mx(p, True)
        ax.text(x, y, t, ha="center", va="center", fontsize=6, zorder=7)
    for a, b, _ in BRIDGES:
        (x1, y1), (x2, y2) = mx(a, True), mx(b, True)
        ax.plot([x1, x2], [y1, y2], color="#9a9a9a", lw=7, solid_capstyle="round", zorder=4)
    for net, color, pts in WIRES:
        xy = [mx(p, True) for p in pts]
        ax.plot([p[0] for p in xy], [p[1] for p in xy], color=color, lw=2.6,
                ls=(0, (2.2, 1.4)) if "inverted" in net else "-", solid_joinstyle="round",
                solid_capstyle="round", dash_capstyle="round", zorder=4)
        for p in (xy[0], xy[-1]):
            ax.add_patch(Circle(p, 0.2, color=color, zorder=5))


def legend(ax):
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    seen = {}
    for net, color, _ in WIRES:
        seen.setdefault(net, color)
    notes = [
        "Points on half holes mean: run the wire between the pads.",
        "The 3V3 wire crosses SER, RCK, SRCK and the 170 V sense wire: use insulated wire.",
        "170 V sense: 2 MΩ from R12's 170 V end, 22 kΩ ∥ 100 nF to GND (C14 minus); the midpoint",
        "goes to the main board's empty A0 socket pin, and on here from 1A to XIAO D0.",
        "On the main board: leave U13 out and bridge its pads 13-12, 11-10, 9-8.",
        "The 74HCT04 inverts: dashed wires carry the inverted SER, RCK and SRCK;",
        "the firmware sends them inverted.",
        "Buttons: the firmware turns on the internal pull-ups on XIAO D6 and D2.",
        "Solder the two 1x15 headers while they sit in the main board's sockets",
        "with the perfboard on top: rows 9 holes apart (22.86 mm).",
        "Check VIN (1O) first: it should beep through to the 7805 output.",
    ]
    lines = 3 + len(seen) + 1 + len(TABLE) + len(notes) + 4
    step = 0.97 / lines
    y = 0.98

    def head(t):
        nonlocal y
        ax.text(0, y, t, fontsize=12, fontweight="bold", va="top")
        y -= step * 1.3

    head("Wires on the solder side")
    for net, color in seen.items():
        ax.plot([0.0, 0.06], [y - step * 0.35] * 2, color=color, lw=4,
                ls=(0, (2.2, 1.4)) if "inverted" in net else "-")
        ax.text(0.08, y, net, va="top", fontsize=10)
        y -= step
    ax.plot([0.0, 0.06], [y - step * 0.35] * 2, color="#9a9a9a", lw=7, solid_capstyle="round")
    ax.text(0.08, y, "solder bridge", va="top", fontsize=10)
    y -= step * 1.6
    head("Connections")
    for i, (a, b, c) in enumerate(TABLE):
        w = "bold" if i == 0 else "normal"
        ax.text(0.0, y, a, fontsize=9.5, va="top", fontweight=w)
        ax.text(0.2, y, b, fontsize=9.5, va="top", fontweight=w)
        ax.text(0.72, y, c, fontsize=9.5, va="top", fontweight=w)
        y -= step
    y -= step * 0.6
    head("Notes")
    for n in notes:
        ax.text(0.0, y, n, fontsize=9.5, va="top")
        y -= step


def main():
    fig = plt.figure(figsize=(28, 12), dpi=100)
    gs = fig.add_gridspec(1, 3, width_ratios=[1, 1, 1.1], wspace=0.04)
    component_side(fig.add_subplot(gs[0]))
    solder_side(fig.add_subplot(gs[1]))
    legend(fig.add_subplot(gs[2]))
    fig.suptitle("Perfboard adapter for the 2017 board: XIAO ESP32-C6 + SN74HCT04N in the NodeMCU sockets",
                 fontsize=16, fontweight="bold", y=0.98)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, bbox_inches="tight", facecolor="white")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
