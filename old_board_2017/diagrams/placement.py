"""Placement drawing of the 2017 board, measured from the photo of the bare boards.

    python old_board_2017/diagrams/placement.py      # needs matplotlib

Coordinates come from images/bare-front.jpg and images/bare-back-xray.jpg (both sides
straightened to the same 2220 × 666 px frame, about 12.0 px/mm, seen from the front).
Expect ±1 mm. Front = tube side (tubes, TPIC6B595s, U13, small resistors); back = the
through-hole parts, NodeMCU and 170 V supply.
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle  # noqa: E402

PX = 12.03  # px per mm
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "images", "placement.png")
W, H = 2220 / PX, 666 / PX

FRONT, BACK = "#1f5fbf", "#c0392b"

# (ref, x0, y0, x1, y1) in px, boxes
FRONT_BOX = [
    ("U5", 222, 12, 344, 168), ("U6", 512, 12, 622, 168), ("U7", 812, 12, 932, 168),
    ("U9", 1052, 12, 1178, 168), ("U8", 1308, 15, 1432, 172), ("U10", 1990, 18, 2112, 172),
    ("U12", 1960, 480, 2112, 615), ("U13", 1678, 285, 1758, 392),
]
FRONT_RES = [  # two-pad resistor footprints by the tubes and drivers (x, y of the pad pair centre)
    ("R1", 370, 200), ("R2", 178, 200), ("R3", 965, 210), ("R4", 780, 210), ("R5", 1478, 190),
    ("R6", 1318, 212), ("R7", 2080, 218), ("R8", 1955, 180), ("R9/R10", 548, 212), ("R11", 1130, 262),
    ("R25", 1052, 262), ("R12", 2120, 398), ("R19", 2160, 545), ("R21", 95, 55), ("R22", 440, 28),
    ("R23", 690, 28), ("R24", 1210, 28), ("R26", 1890, 42),
]
TUBES = [("NX1", 282, 330), ("NX2", 875, 330), ("NX3", 1420, 330), ("NX4", 1978, 322)]
BACK_BOX = [
    ("U1 NodeMCU", 1555, 75, 1870, 645), ("U2", 1330, 490, 1515, 612), ("U4 7805", 43, 153, 107, 287),
    ("U11 MC34063", 196, 492, 318, 615), ("Q1", 613, 538, 680, 605), ("D1", 667, 486, 759, 534),
    ("D2", 393, 553, 460, 587), ("RV1", 903, 517, 963, 640), ("CON1 12 V", 333, 600, 427, 660),
    ("L1", 480, 380, 655, 480),
]
BACK_ROUND = [("C4 220µ", 365, 478, 52), ("Q2", 548, 568, 26)]
BACK_RES = [("R13", 158, 560), ("R14", 158, 520), ("R15", 482, 625)]
CAPS = [  # small electrolytics on the back
    ("C5", 152, 40), ("C6", 470, 40), ("C7", 745, 40), ("C9", 985, 42), ("C8", 1245, 40),
    ("C12", 1505, 48), ("C10", 1935, 42), ("C11", 62, 105), ("C13", 62, 392), ("C3?", 680, 470),
    ("C1?", 1010, 420), ("C16", 1505, 465), ("C14", 1928, 600),
]
HOLES = [(45, 40), (2168, 40), (45, 622), (2168, 622), (1150, 330)]


def mm(v):
    return v / PX


def main():
    fig, ax = plt.subplots(figsize=(16, 5.6))
    ax.add_patch(FancyBboxPatch((0, 0), W, H, boxstyle="round,pad=0,rounding_size=1.5",
                                fill=False, lw=1.6, ec="black"))
    for x, y in HOLES:
        ax.add_patch(Circle((mm(x), mm(y)), 1.6, fill=False, lw=1.2, ec="black"))
    for ref, x, y in TUBES:
        ax.add_patch(Circle((mm(x), mm(y)), 10.5, fill=False, lw=1.4, ec=FRONT))
        ax.add_patch(Circle((mm(x), mm(y)), 5.2, fill=False, lw=0.8, ec=FRONT, ls=":"))
        ax.text(mm(x), mm(y), ref, ha="center", va="center", color=FRONT, fontsize=11, weight="bold")
    for ref, x0, y0, x1, y1 in FRONT_BOX:
        ax.add_patch(Rectangle((mm(x0), mm(y0)), mm(x1 - x0), mm(y1 - y0), fill=False, lw=1.3, ec=FRONT))
        ax.text(mm((x0 + x1) / 2), mm((y0 + y1) / 2), ref, ha="center", va="center", color=FRONT, fontsize=9)
    for ref, x, y in FRONT_RES:
        ax.add_patch(Rectangle((mm(x) - 1.8, mm(y) - 0.9), 3.6, 1.8, fill=False, lw=0.9, ec=FRONT))
        ax.text(mm(x), mm(y) + 2.0, ref, ha="center", va="top", color=FRONT, fontsize=6.5)
    for ref, x0, y0, x1, y1 in BACK_BOX:
        ax.add_patch(Rectangle((mm(x0), mm(y0)), mm(x1 - x0), mm(y1 - y0), fill=False, lw=1.3, ec=BACK, ls="--"))
        ty = mm(y0) + 2.5 if ref.startswith("U1 ") else mm((y0 + y1) / 2)
        ax.text(mm((x0 + x1) / 2), ty, ref, ha="center", va="center", color=BACK, fontsize=8)
    for ref, x, y, r in BACK_ROUND:
        ax.add_patch(Circle((mm(x), mm(y)), mm(r), fill=False, lw=1.2, ec=BACK, ls="--"))
        ax.text(mm(x), mm(y), ref, ha="center", va="center", color=BACK, fontsize=7)
    for ref, x, y in BACK_RES:
        ax.add_patch(Rectangle((mm(x) - 1.8, mm(y) - 0.9), 3.6, 1.8, fill=False, lw=0.9, ec=BACK, ls="--"))
        ax.text(mm(x) - 2.3, mm(y), ref, ha="right", va="center", color=BACK, fontsize=6.5)
    for ref, x, y in CAPS:
        ax.add_patch(Circle((mm(x), mm(y)), 2.5, fill=False, lw=0.9, ec=BACK, ls="--"))
        ax.text(mm(x) + 2.8, mm(y), ref, ha="left", va="center", color=BACK, fontsize=6.5)
    # NodeMCU header rows with pin names (antenna towards the bottom edge)
    left = ["VIN", "GND", "RST", "EN", "3V3", "GND", "CLK", "SD0", "CMD", "SD1", "SD2", "SD3", "RSV", "RSV", "A0"]
    right = ["3V3", "GND", "TX", "RX", "D8", "D7", "D6", "D5", "GND", "3V3", "D4", "D3", "D2", "D1", "D0"]
    for i in range(15):
        y = mm(150 + i * 30.86)
        ax.text(mm(1575) + 1.2, y, left[i], fontsize=5.2, va="center", color=BACK)
        ax.text(mm(1849) - 1.2, y, right[i], fontsize=5.2, va="center", ha="right", color=BACK)
        ax.add_patch(Circle((mm(1575), y), 0.6, color=BACK))
        ax.add_patch(Circle((mm(1849), y), 0.6, color=BACK))
    ax.text(mm(1712), mm(625), "antenna", ha="center", color=BACK, fontsize=7)
    ax.set_xlim(-3, W + 3)
    ax.set_ylim(H + 3, -6)
    ax.set_aspect("equal")
    ax.set_xlabel("mm (seen from the front, tube side)")
    ax.set_title(f"2017 board, about {W:.0f} × {H:.0f} mm.  Blue = front (tubes, SMD).  "
                 "Red dashed = back (through-hole, NodeMCU, 170 V).  From a photo: ±1 mm.", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT, dpi=130)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
