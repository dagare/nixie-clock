"""The two sense dividers drawn as through-hole parts, with the resistor
colour bands, as they are soldered on the main board (see sense-dividers.py for the schematic).

Run: python3 old_board_2017/diagrams/sense-parts.py  (needs matplotlib)
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Ellipse, FancyBboxPatch, Rectangle

OUT = Path(__file__).resolve().parent.parent / "images" / "sense-parts.png"

COL = {"black": "#111111", "brown": "#7b4a1e", "red": "#d62020", "orange": "#ff8c1a", "yellow": "#f2d21b",
       "green": "#1f9e3a", "blue": "#2060d0", "violet": "#8a3fc4", "grey": "#8c8c8c", "white": "#f4f4f4",
       "gold": "#c9a227"}
DIGITS = ["black", "brown", "red", "orange", "yellow", "green", "blue", "violet", "grey", "white"]
LEG, BODY = "#9a9a9a", "#e9d3a8"


def bands(ohms):
    """Four-band code: two digits, multiplier, gold."""
    e = 0
    while ohms >= 100:
        ohms /= 10
        e += 1
    d = int(round(ohms))
    return [DIGITS[d // 10], DIGITS[d % 10], DIGITS[e], "gold"]


def resistor(ax, a, b, ohms, text, side=1):
    """Through-hole resistor from a to b (horizontal or vertical), label on one side."""
    (x1, y1), (x2, y2) = a, b
    ax.plot([x1, x2], [y1, y2], color=LEG, lw=2, zorder=2, solid_capstyle="round")
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    horiz = abs(x2 - x1) >= abs(y2 - y1)
    L, W = 1.5, 0.5
    if horiz:
        ax.add_patch(FancyBboxPatch((cx - L / 2, cy - W / 2), L, W, boxstyle="round,pad=0,rounding_size=0.22",
                                    fc=BODY, ec="#6b5530", lw=1, zorder=3))
        for i, c in enumerate(bands(ohms)):
            x = cx - L / 2 + 0.28 + i * 0.27 + (0.12 if i == 3 else 0)
            ax.add_patch(Rectangle((x - 0.06, cy - W / 2), 0.12, W, fc=COL[c], ec="none", zorder=4))
        ax.text(cx, cy + side * 0.6, text, ha="center", va="bottom" if side > 0 else "top", fontsize=9.5,
                zorder=5)
    else:
        ax.add_patch(FancyBboxPatch((cx - W / 2, cy - L / 2), W, L, boxstyle="round,pad=0,rounding_size=0.22",
                                    fc=BODY, ec="#6b5530", lw=1, zorder=3))
        top = max(y1, y2)
        for i, c in enumerate(bands(ohms)):
            y = cy + L / 2 - 0.28 - i * 0.27 - (0.12 if i == 3 else 0)
            ax.add_patch(Rectangle((cx - W / 2, y - 0.06), W, 0.12, fc=COL[c], ec="none", zorder=4))
        ax.text(cx + side * 0.45, cy, text, ha="left" if side > 0 else "right", va="center", fontsize=9.5,
                zorder=5)


def disc(ax, a, b, text="104"):
    """Ceramic disc capacitor with its legs from a to b (vertical)."""
    (x1, y1), (x2, y2) = a, b
    ax.plot([x1, x2], [y1, y2], color=LEG, lw=2, zorder=2)
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    ax.add_patch(Ellipse((cx, cy), 0.75, 0.95, fc="#d98a2b", ec="#7a4510", lw=1, zorder=3))
    ax.text(cx, cy, text, ha="center", va="center", fontsize=8, color="#3a2005", fontweight="bold", zorder=4)
    ax.text(cx + 0.5, cy, "100 nF", ha="left", va="center", fontsize=9, zorder=5)


def wire(ax, pts, color, lw=3.5):
    ax.plot([p[0] for p in pts], [p[1] for p in pts], color=color, lw=lw, solid_capstyle="round",
            solid_joinstyle="round", zorder=1)


def joint(ax, p):
    ax.add_patch(Circle(p, 0.13, fc="#cfcfcf", ec="#555", lw=1, zorder=6))


def tag(ax, p, text, ha="center", va="center", color="#111"):
    ax.text(*p, text, ha=ha, va=va, fontsize=10, color=color, zorder=6,
            bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#999", lw=0.8))


def gnd_bar(ax, x1, x2, y):
    wire(ax, [(x1, y), (x2, y)], "#222", lw=3)


fig, axes = plt.subplots(1, 2, figsize=(15, 8.5), gridspec_kw={"wspace": 0.08})
for ax in axes:
    ax.set_aspect("equal")
    ax.axis("off")


def divider(ax, title, top, r_top, t_top, r_bot, t_bot, out, out_col, note, gnd):
    ax.set_xlim(-1, 10)
    ax.set_ylim(-1.5, 9)
    ax.set_title(title, fontsize=15, fontweight="bold")
    tag(ax, (4, 8.2), top)
    wire(ax, [(4, 7.7), (4, 6.9)], "#c0392b")
    resistor(ax, (4, 6.9), (4, 3.9), r_top, t_top, side=1)
    node = (4, 3.9)
    joint(ax, node)
    wire(ax, [node, (6, 3.9)], LEG, lw=2)
    joint(ax, (6, 3.9))
    resistor(ax, (6, 3.9), (6, 0.9), r_bot, t_bot, side=-1)
    wire(ax, [(6, 3.9), (8.3, 3.9)], LEG, lw=2)
    disc(ax, (8.3, 3.9), (8.3, 0.9))
    gnd_bar(ax, 6, 8.3, 0.9)
    joint(ax, (6, 0.9))
    wire(ax, [(6, 0.9), (6, 0.1)], "#222")
    tag(ax, (6, -0.3), gnd)
    wire(ax, [node, (0.6, 3.9)], out_col)
    tag(ax, (0.6, 4.7), out, va="bottom")
    ax.text(4.5, -1.3, note, ha="center", va="center", fontsize=10, style="italic")


divider(axes[0], "170 V sense", "R12, the 170 V end\n(not the anode end)", 2_000_000,
        "2 MΩ\nred black green gold", 22_000, "22 kΩ\nred red orange gold",
        "socket A0 (1A)\n→ XIAO D0", "#e6ab02", "170 V → 1.95 V. Heat-shrink over the 2 MΩ and the joints.",
        "GND: C14 minus")
divider(axes[1], "12 V sense", "+12 V", 82_000, "82 kΩ\ngrey red orange gold", 8_200,
        "8.2 kΩ\ngrey red red gold", "socket RSV (1B)\n→ XIAO D1", "#17becf", "11.6 V → 1.05 V", "GND")

fig.suptitle("Sense dividers on the main board: through-hole parts", fontsize=17,
             fontweight="bold", y=0.99)
OUT.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT, bbox_inches="tight", facecolor="white", dpi=110)
print("wrote", OUT)
