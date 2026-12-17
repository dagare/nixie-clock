# Connections of the 2017 board

* [`connections.py`](connections.py): every pin on the board and what it connects to, as a
  Python list of strings such as `"U1.11 - U3.5"` or `"U1.3 - NC"`. Supply pins name the supply
  (`"U1.2 - GND"`). Print one part with `python3 connections.py U13.`
* [`chips/`](chips): a close-up of every chip, transistor, diode and tube, RV1 and CON1 from the
  scans, with each pad outlined at its size and numbered, pin 1 in red. The tubes also show each
  pin's function (IN-14: 1 anode, 2 and 13 the commas, 3–11 the digits 1–9, 12 the digit 0). Each side is shown as you see it when you look at that side of the
  board, turned like the scans (the board upright, the power connector at the top): the side with
  the part's silkscreen on the left, the other side on the right. SMD parts only show their own
  side.

Both are generated from the KiCad files in [`../kicad`](../kicad), so they show what the
schematic says: measured, traced from the scans, or assumed (see [`../README.md`](../README.md)
and [`../kicad/README.md`](../kicad/README.md)). Regenerate them after changing the schematic:

```sh
python3 old_board_2017/kicad/tools/gen_connections.py
kicad-python old_board_2017/kicad/tools/chip_views.py dump pads.json
python3 old_board_2017/kicad/tools/chip_views.py render pads.json front.png back.png old_board_2017/connections/chips
```

`front.png` and `back.png` are the scans as `trace_scan.py` rectifies them (20 px/mm, board
coordinates, both seen from the front).
