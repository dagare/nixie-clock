# 2017 board in KiCad (reconstructed)

A KiCad 10 project for the 2017 nixie board, rebuilt from photos and flatbed scans of a bare board
(`../images/scan-top.jpg` is the NodeMCU side, `scan-bottom.jpg` the tube side; the `-pins` copies
carry hand-written pin numbers). The original EasyEDA project no longer exists.

| File | What |
|---|---|
| `nixie-2017.kicad_sch`, `nixie-2017-schematic.pdf` | Schematic, one A1 sheet. Every signal is a wire; supplies use power symbols. |
| `nixie-2017.kicad_pcb` | Board: 185 × 55.4 mm, 2 layers, with the 2017 routing traced from the scans. |
| `old2017.kicad_sym`, `old2017.pretty/` | IN-14, TPIC6B595, NodeMCU, IRFD220 (HEXDIP, pins as wired on the board: 1 G, 2 S, 3/4 D), MPSA55 (E B C); footprints for the NodeMCU and the large inductor. |
| `tools/parts.py` | Measured position of every part. |
| `tools/place.py`, `tools/gen_sch.py`, `tools/gen_pcb.py` | Generators (run with `kicad-python`). |
| `tools/trace_scan.py` | Turns the scanned copper into tracks and vias (numpy, scipy, opencv-python, scikit-image, Pillow). |

```sh
kicad-python old_board_2017/kicad/tools/gen_sch.py         # schematic, then checks KiCad's netlist against the intended one
SCAN_PYTHON=python3 kicad-python old_board_2017/kicad/tools/gen_pcb.py trace   # parts, nets and the 2017 copper
kicad-python old_board_2017/kicad/tools/gen_pcb.py finish  # GND pours
```

`SCAN_PYTHON` is a Python that has the packages `trace_scan.py` needs. `gen_pcb.py route` (fastroute)
routes the board anew instead; that was the first version, before the scans.

![Board](../images/kicad-2017-pcb.png)

**The tracks are the 2017 routing, traced from 6.7 px/mm scans.** Paths, layers, vias and track
widths follow the original to within about 0.15 mm, redrawn as KiCad tracks. The nets come from the
schematic. Where the scan is too coarse the board is not finished; see *Checks*. Read the netlist
notes below before ordering it.

### How the copper was traced

`trace_scan.py` lines each scan up on the five mounting holes and the round pads, removes the
silkscreen, and splits the copper (grey under the mask) from bare board (dark). Each copper island
is thinned to a centre line and drawn as tracks, with the width measured across it; vias are the
rings with a dark centre found at the same place on both sides. An island takes the net its pads
have in the schematic. The large pour islands are left to the GND zones, and thin gaps inside them
split off the tracks that run through the pour. Breaks where a track is thinner than the scan can
show are bridged when two loose ends face each other.

## How it was read

The photos were straightened on the four corner holes and laid on top of each other. Copper was
found by its brightness under the solder mask, the silkscreen was removed, and each copper island
was coloured so a trace can be followed from pad to pad. Where that was unclear (copper pours,
traces cut by silkscreen text, vias) the crops were read by eye.

## What is traced and what is assumed

| Part of the circuit | Status |
|---|---|
| Positions of all parts and holes | Measured |
| Driver → tube cathodes, all four tubes | Traced on most pins; the rest follows the same pattern on every tube |
| Driver chain U5 → U6 → U7 → U9 → U8 → U10 → U12 | Traced (SER OUT → SER IN), U5 → U6 and U10 → U12 by pattern |
| G (pin 9) of every TPIC6B595 to GND | Traced on U5, U7, U10 |
| Dot resistors R1–R8 (100 kΩ) in series with the dots | Traced |
| Anode resistors R9–R12 (22 kΩ), one per tube, from +170 V | Traced on NX1, NX2 |
| U13: D8 → 13/12, D7 → 11/10, D6 → 9/8; unused inputs 1, 3, 5 to +5 V | Traced |
| U13 pin 12 (D8) → SRCK of the drivers | Traced to U10 |
| U13 pin 10 (D7) → RCK (U5 pin 12), pin 8 (D6) → SER IN (U5 pin 3) | Traced (measured) |
| 10 kΩ by each driver (R19, R21–R26) as SRCLR pull-up to +5 V | R25: traced (U9 pin 8, and a via to the +5 V track on the back). R22: one end traced to +5 V. The others **assumed** from the pattern. |
| Decoupling C5–C10, C14 per driver; C12, C13 on +5 V; C16, C17 on +3.3 V | **Assumed** from position |
| RTC module U2 (ZS-042): 1 GND, 2 +3.3 V, 3 SDA = D2, 4 SCL = D1, 5 SQW = D0 | Traced (measured) |
| Button header U3: 5 MIN = D4 (measured), 4 HOUR = D0, 3 GND, 2 +3.3 V | Traced |
| CON1: pin 1 +12 V, pins 2 and 3 GND | Traced |
| 170 V supply (U11, Q1, Q2, D1, D2, L1, R13–R18, RV1, C1–C4, C15) | Parts measured; **wiring taken from the MC34063 + external MOSFET circuit**. R13/R14 to pins 6/7/8 traced. Divider values measured: R16 473 kΩ, R17 13.7 kΩ, R18 4 kΩ (series SMD parts). |
| NodeMCU D3, D5, A0 | Not used: no tracks |

Firmware notes:

- Each tube is fed by one full driver (digits 3, 2, 1, left dot, right dot, 0, 9, 8 on DRAIN0–7)
  and half of another (digits 7, 6, 5, 4). NX4's half is U12 DRAIN4–7 (traced in the scans; it was
  DRAIN0–3 before). U9 DRAIN0–3 and U12 DRAIN0–3 are unused.
- U13 is an inverter: data, clock and latch arrive inverted at the drivers. With the perfboard
  adapter U13 is left out and bridged, but the 74HCT04 on the perfboard inverts them the same way.
- Tube pads: 1 anode, 2 left dot, 3–11 digits 1–9, 12 digit 0, 13 right dot.
- Driver pins: D8 = SRCK (clock), D7 = RCK (latch), D6 = SER (data).
- Buttons pull D4 (MIN) and D0 (HOUR) to GND; there are no pull-up resistors on the board. D0 also
  carries the RTC's SQW, and the module's pull-up on SQW is the only pull-up D0 has.
- U2 and U3 are numbered from the square pad.
- [`../connections`](../connections) lists every pin's connections and has a numbered close-up
  of every chip from the scans, each side as you see it on the board.

## Checks

- `gen_sch.py` exports KiCad's netlist and compares it with the intended one: 93 nets match.
- ERC: two errors that are wanted (the MC34063 switch pins 1 and 8 sit straight on the supply node
  that carries the PWR_FLAG) and seven warnings that the 74HC04 copy differs from KiCad's library.
- DRC with the traced copper: about 58 connections are still open (KiCad shows them as ratsnest
  lines). Most are thin tracks the scan breaks up, a few missed vias, and the +12 V / current-sense
  copper around U11, which is a pour on the original. Short spots are left where a traced track
  runs over a pad or track it does not belong to: at C4 and D1 (+170 V copper), U1 pin 20, and
  between D0 and D4 next to U1 pin 15. The last two matter: in the scans the
  MIN button's track and the SQW track both end at U1 pin 15, but MIN is measured to U1 pin 11.
  Silkscreen and five courtyard overlaps are as on the 2017 board. Fix these in KiCad before ordering.
- Two copper islands join pads that the schematic keeps apart, so they are left out of the traced
  copper. Check them with a meter on a bare board: R9 pad 1 (+170 V) and C15 +, U11 pin 6 (Vcc) and
  R13 pad 1. On the back C4 + and C15 + are joined by a short track (both 12 V bulk capacitors), so
  the +170 V copper reaching C4 comes from the same island as R9.
- The electrolytic capacitors are placed where their pads are in the scans (C7 was a pitch out,
  C9 about 1 mm).
- RV1 was a pitch out and turned the wrong way; it now sits on its pads in the scans. Its wiper and
  one end both go to the GND pour, so it works as a variable resistor from R18 to GND.
- Q2's square pad (1) is on GND. With the MPSA55's pinout (1 E, 2 B, 3 C) that puts the emitter on
  GND, and the PNP cannot empty the gate. The schematic shows it the way that works: mount the
  transistor turned round, emitter in pad 3 (the gate side), collector in the square pad.
