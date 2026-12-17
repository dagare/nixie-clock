"""Perfboard adapter: XIAO ESP32-C6 + SN74HCT04N in place of the NodeMCU on the 2017 board.

Draws old_board_2017/images/perfboard-adapter.png: the component side and the solder side (mirrored),
on a 5 x 7 cm perfboard (18 x 24 holes, 2.54 mm).

The component side is drawn in the same orientation as the main board seen from the back (the
NodeMCU side) with the D0/A0 end up and VIN at the bottom left, so it matches the sockets when you
look down on them.

The XIAO is turned 180 degrees (USB-C down) so that its pins line up with the NodeMCU pins they
replace: the buttons and the RTC are straight wires, the power pins sit next to the left header and
no wire crosses another. The USB-C plug sits high enough to reach over the 74HCT04.

    python3 old_board_2017/diagrams/perfboard.py      (needs matplotlib)
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

OUT = Path(__file__).resolve().parent.parent / "images" / "perfboard-adapter.png"
COLS, ROWS = 18, 24
ROW = "ABCDEFGHIJKLMNOPQRSTUVWX"
CUT = 18.55                                  # the rows below R can be cut off

# --- placement (component side) ------------------------------------------------------------------
# NodeMCU headers, 9 holes apart (22.86 mm), rows C..Q. Left header = NodeMCU pins 16-30, right = 15-1.
LEFT = ["A0", "RSV", "RSV", "SD3", "SD2", "SD1", "CMD", "SD0", "CLK", "GND", "3V3", "EN", "RST", "GND", "VIN"]
RIGHT = ["D0", "D1", "D2", "D3", "D4", "3V3", "GND", "D5", "D6", "D7", "D8", "RX", "TX", "GND", "3V3"]
HL, HR, H0 = 4, 13, 3                       # header columns, first row (C)
USED_L = {"GND", "3V3", "VIN"}
USED_R = {"D0", "D1", "D2", "D4", "D6", "D7", "D8", "GND"}
# XIAO ESP32-C6 turned 180 degrees (USB-C down), pins in columns 5 and 11, rows B..H.
XL = ["D7", "D8", "D9", "D10", "3V3", "GND", "5V"]
XR = ["D6", "D5", "D4", "D3", "D2", "D1", "D0"]
XCL, XCR, X0 = 5, 11, 2
USED_X = {"D8", "D9", "D10", "3V3", "GND", "5V", "D5", "D4", "D3", "D1"}
# SN74HCT04N turned 180 degrees: pin 1 bottom right (H17 = Q8), pins 1-7 up column 8, 8-14 down column 5.
DL, DR, D0 = 5, 8, 11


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


DIODE_K, DIODE_A = (5, 10), (6, 10)          # 1N5819 standing up: cathode J5, anode J6
CAP = [(3, 16), (3, 17)]                     # 100 nF: P3 to GND, Q3 to VIN

RED, DRED, BLACK, ORANGE = "#d62728", "#8b0000", "#222222", "#ff7f0e"
# --- wires on the solder side: (net, colour, points in component-side grid coordinates) -----------
# Points on half holes run between the pads.
WIRES = [
    ("5V to the XIAO (after the diode)", DRED, [xiao("5V"), DIODE_K]),
    ("VIN 5 V", RED, [DIODE_A, (5.5, 10.5), (5.5, 16.5), ic(14)]),
    ("VIN 5 V", RED, [ic(11), (5.5, 14)]),
    ("GND", BLACK, [xiao("GND"), (4.5, 7.5), (4.5, 11.5), hdr("GND", "L", 0)]),
    ("GND", BLACK, [ic(7), (8.5, 10.5), (12.5, 9.5), hdr("GND", "R", 0)]),
    ("3V3", ORANGE, [xiao("3V3"), (4.5, 6.5), (3.5, 6.5), (3.5, 12.5), hdr("3V3", "L")]),
    ("HOUR + SQW", "#2ca02c", [xiao("D5"), hdr("D0")]),
    ("SCL", "#17becf", [xiao("D4"), hdr("D1")]),
    ("SDA", "#1f77b4", [xiao("D3"), hdr("D2")]),
    ("MIN", "#8fbc1f", [xiao("D1"), hdr("D4")]),
    ("SER", "#9467bd", [xiao("D8"), (7.5, 3), (7.5, 13), ic(5)]),
    ("RCK", "#e377c2", [xiao("D9"), (7, 4), (7, 15), ic(3)]),
    ("SRCK", "#8c564b", [xiao("D10"), (6.5, 5), (6.5, 17), ic(1)]),
    ("SER inverted", "#9467bd", [ic(6), (8.5, 11.5), (12.5, 11.5), hdr("D6")]),
    ("RCK inverted", "#e377c2", [ic(4), (8.5, 13.5), (11.5, 12.5), (12.5, 12.5), hdr("D7")]),
    ("SRCK inverted", "#8c564b", [ic(2), (8.5, 15.5), (12.5, 13.5), hdr("D8")]),
]
# Solder bridges between neighbouring holes.
BRIDGES = [
    (hdr("VIN", "L"), ic(14)),               # VIN -> 74HCT04 VCC
    (hdr("GND", "L", 0), ic(9)),             # unused input 9 -> GND
    (hdr("GND", "L", 1), ic(13)),            # unused input 13 -> GND
    (CAP[0], hdr("GND", "L", 1)),
    (CAP[1], hdr("VIN", "L")),
]


def hole(p):
    return f"{ROW[int(p[1]) - 1]}{int(p[0])}"


TABLE = [
    ("NodeMCU pin", "goes to", "what"),
    ("VIN (Q4)", f"74HCT04 pin 14 (bridge); 1N5819 anode {hole(DIODE_A)}", "5 V from the 7805"),
    ("", f"1N5819 cathode {hole(DIODE_K)} -> XIAO 5V", "stops USB feeding the clock"),
    ("GND (L4, P4)", "XIAO GND; 74HCT04 pins 9 and 13", "ground"),
    ("GND (I13)", "74HCT04 pin 7", "ground"),
    ("3V3 (M4)", "XIAO 3V3", "feeds the RTC"),
    ("D0 (C13)", "XIAO D5", "HOUR button, RTC SQW"),
    ("D1 (D13)", "XIAO D4", "SCL (RTC)"),
    ("D2 (E13)", "XIAO D3", "SDA (RTC)"),
    ("D4 (G13)", "XIAO D1", "MIN button"),
    ("D6 (K13)", "74HCT04 pin 6  (pin 5 <- XIAO D8)", "SER, inverted"),
    ("D7 (L13)", "74HCT04 pin 4  (pin 3 <- XIAO D9)", "RCK, inverted"),
    ("D8 (M13)", "74HCT04 pin 2  (pin 1 <- XIAO D10)", "SRCK, inverted"),
    ("", "74HCT04 pin 11 -> VIN", "unused input"),
    ("", "100 nF P3-Q3, bridged to P4 and Q4", "decoupling"),
]


def mx(p, mirror):
    return (COLS + 1 - p[0], p[1]) if mirror else p


def board(ax, title, mirror):
    ax.set_xlim(-2.2, COLS + 3.2)
    ax.set_ylim(ROWS + 1.6, -1.6)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(title, fontsize=14, fontweight="bold", pad=8)
    ax.add_patch(FancyBboxPatch((0.35, 0.35), COLS + 0.3, ROWS + 0.3, boxstyle="round,pad=0,rounding_size=0.4",
                                fc="#c8793d", ec="#7a4a22", lw=1.5, zorder=0))
    ax.add_patch(Rectangle((0.35, CUT + 0.05), COLS + 0.3, ROWS + 0.65 - CUT - 0.05, fc="white", alpha=0.45,
                           ec="none", zorder=1))
    ax.plot([0.1, COLS + 0.9], [CUT, CUT], ls=(0, (4, 3)), color="#555", lw=1, zorder=2)
    ax.text(COLS / 2 + 0.5, 21.6, "can be cut off", ha="center", fontsize=10, color="#555", zorder=2)
    for c in range(1, COLS + 1):
        for r in range(1, ROWS + 1):
            ax.add_patch(Circle(mx((c, r), mirror), 0.27, fc="#e8b27c", ec="#9b5f2c", lw=0.6, zorder=1))
            ax.add_patch(Circle(mx((c, r), mirror), 0.1, fc="#3b2a1a", zorder=1))
    for c in range(1, COLS + 1):
        x, _ = mx((c, 0), mirror)
        ax.text(x, -0.05, str(c), ha="center", va="center", fontsize=7, color="#444")
    for r in range(1, ROWS + 1):
        ax.text(-0.15 if not mirror else COLS + 1.15, r, ROW[r - 1], ha="center", va="center", fontsize=7,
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
            on = n in used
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
    label(ax, 2.2, 1.4, "1x15 header\npins 16-30", "center", size=7.5)
    label(ax, 14.6, 1.4, "1x15 header\npins 15-1", "center", size=7.5)
    # 74HCT04 (under the XIAO's USB-C plug).
    ax.add_patch(Rectangle((DL + 0.35, D0 - 0.8), DR - DL - 0.7, 7.6, fc="#222", ec="#000", zorder=3))
    ax.add_patch(Circle(((DL + DR) / 2, D0 + 6.8), 0.35, fc="#c8793d", ec="#000", zorder=4))
    ax.text((DL + DR) / 2, D0 + 3.2, "SN74HCT04N", ha="center", va="center", fontsize=8, color="white",
            rotation=90, zorder=6)
    for p in range(1, 15):
        pad(ax, ic(p), False, square=(p == 1))
        x, y = ic(p)
        ax.text(x + (0.42 if x == DL else -0.42), y, str(p), ha="left" if x == DL else "right", va="center",
                fontsize=7, color="white", zorder=6)
    label(ax, (DL + DR) / 2, D0 + 7.5, "pin 1 = Q8, notch down", "center", size=7)
    # XIAO, turned 180 degrees.
    ax.add_patch(FancyBboxPatch((XCL - 0.45, X0 - 1.13), XCR - XCL + 0.9, 8.26,
                                boxstyle="round,pad=0,rounding_size=0.5", fc="#1d1d1d", ec="#000", lw=1, zorder=3,
                                alpha=0.93))
    ax.text(8, X0 + 2.6, "XIAO\nESP32-C6\n(turned 180°)", ha="center", va="center", fontsize=9.5, color="white",
            fontweight="bold", zorder=6)
    for names, col, ha, dx in ((XL, XCL, "left", 0.45), (XR, XCR, "right", -0.45)):
        for i, n in enumerate(names):
            pad(ax, (col, X0 + i), False, color="#e0c060" if n in USED_X else "#8a7a40")
            ax.text(col + dx, X0 + i, n, ha=ha, va="center", fontsize=7.5, color="white", zorder=6)
    ax.add_patch(Rectangle((7.0, X0 + 6.4), 2.0, 1.6, fc="#b8b8b8", ec="#555", zorder=7, alpha=0.95))
    ax.text(8, X0 + 7.2, "USB-C", ha="center", va="center", fontsize=7, color="#222", zorder=8)
    label(ax, 10.6, X0 + 8.6, "USB-C reaches over\nthe 74HCT04", "center", size=7)
    # Diode standing up: body over the cathode hole, anode lead bent over to the next hole.
    pad(ax, DIODE_K, False)
    pad(ax, DIODE_A, False)
    ax.add_patch(Circle(DIODE_K, 0.42, fc="#111", ec="#000", zorder=5))
    ax.add_patch(Circle(DIODE_K, 0.42, fc="none", ec="#ddd", lw=2, zorder=6))
    ax.plot([DIODE_K[0], DIODE_A[0]], [DIODE_K[1] - 0.1, DIODE_A[1]], color="#999", lw=1.5, zorder=5)
    label(ax, 2.2, DIODE_K[1], "1N5819 upright\nband (K) in J5,\nanode lead J6", "center", size=6.5)
    # Capacitor.
    for p in CAP:
        pad(ax, p, False)
    ax.add_patch(FancyBboxPatch((2.6, 15.65), 0.8, 1.7, boxstyle="round,pad=0,rounding_size=0.35", fc="#e8a33a",
                                ec="#8a5a10", zorder=4))
    label(ax, 1.6, 16.5, "100 nF", "center", size=7)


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
    x, y = mx(DIODE_K, True)
    ax.text(x, y, "K", ha="center", va="center", fontsize=6, zorder=7)
    x, y = mx(DIODE_A, True)
    ax.text(x, y, "A", ha="center", va="center", fontsize=6, zorder=7)
    for a, b in BRIDGES:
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
        "No wire crosses another. Points on half holes mean: run the wire between the pads.",
        "On the main board: leave U13 out and bridge its pads 13-12, 11-10, 9-8.",
        "The 74HCT04 inverts: dashed wires carry the inverted SER, RCK and SRCK;",
        "the firmware sends them inverted.",
        "Buttons: the firmware turns on the internal pull-ups on XIAO D5 and D1.",
        "Solder the two 1x15 headers while they sit in the main board's sockets",
        "with the perfboard on top: rows 9 holes apart (22.86 mm).",
        "Check VIN (Q4) first: it should beep through to the 7805 output.",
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
    fig = plt.figure(figsize=(30, 15), dpi=100)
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
