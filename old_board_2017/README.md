# The old board (2017)

The first version of the clock, from February 2017. It uses an ESP8266 (NodeMCU), seven TPIC6B595
drivers and four IN-14 tubes. The 170 V supply was copied from a ready-made MC34063 module.

No design files have survived. This folder holds a **drawing reconstructed from photos**, so that
a second, unused board can be soldered. Anything marked **?** is a guess: measure before trusting it.

<img src="images/bare-pcb.jpg" alt="Bare boards, top and bottom" width="600">

The fab order number on the bottom side, `49936A-Y5694-170220`, dates the board to 2017-02-20.

## Block diagram

![Block diagram](images/old-block-diagram.png)

Source: [`diagrams/block-diagram.puml`](diagrams/block-diagram.puml).

## Parts

| Ref | Part | Confidence | Notes |
|---|---|---|---|
| U1 | NodeMCU V3 (Lolin, ESP-12F / ESP8266) | Confirmed | Plugs into 2 × 15 female headers. Its own AMS1117 makes 3.3 V. |
| U2 | DS3231 RTC module, ZS-042 (DS3231M + AT24C32) | Confirmed | 5-pin row; the module's 32K pin is not fitted. Pin 1 is the square pad: 1 GND, 2 VCC = 3.3 V, 3 SDA = D2, 4 SCL = D1, 5 SQW = D0 (shared with the HOUR button). CR2032 on the back. |
| U3 | 6-pin header to the buttons | Confirmed | Pin 1 is the square pad. 5 MIN = D4 (measured), 4 HOUR = D0 (traced), 3 GND, 2 has a track to 3.3 V, 1 and 6 open. |
| U4 | 7805, TO-220 | Likely | 5 V for the drivers and NodeMCU Vin. |
| U5–U10, U12 | TPIC6B595, SOIC-20 | Confirmed | 7 × 8 = 56 outputs for 4 × (10 digits + 2 dots). Chained. |
| U13 | Hex gate, SOIC-14, 7404 pinout (74HCT04 / 74AHCT04?) | Traced | D8 → pin 13, D7 → pin 11, D6 → pin 9; outputs 12, 10, 8 to the drivers. Gates 1–3 unused. Replaced on the built board by a DIP-14 SN74HCT04N (TI) with green wire. |
| NX1–NX4 | IN-14 | Confirmed | |
| R1–R8 | 100 kΩ (104), SMD | Confirmed | Decimal points (left and right dot), two per tube: about 0.3 mA each. |
| Anode resistors | 22 kΩ ±5 % (red red orange gold), through-hole | Confirmed | One per tube: (170 − 140 V) / 22 kΩ ≈ 1.4 mA. |
| R19, R21–R26 | 10 kΩ (103) | Value confirmed | One per TPIC6B595: pull-up from +5 V to SRCLR (pin 8), so the shift registers are never cleared. R25 (U9) traced; R24 is U8's, by position. |
| R9–R12 | Through-hole pads by the tubes | Traced | The anode resistors above, one per tube. Two extra through-hole resistors were added later on the built board. |
| U11 | MC34063, DIP-8 | Confirmed | 170 V boost controller. |
| Q1 | IRFD220, HEXDIP-4 | Confirmed | 200 V / 0.8 Ω MOSFET: little margin at 170 V. The scans show the square pad going to the gate drive (D2, Q2) and the pad next to it to GND, so the board treats pin 1 as gate and pin 2 as source. **Check against the IRFD220 datasheet before soldering**: if the datasheet's pin 1 is the source, the part cannot be turned to fit. |
| Q2 | MPSA55, TO-92 (PNP) | Confirmed | Empties the MOSFET gate when pin 2 turns off. The square pad (pad 1) is on GND, so mount the MPSA55 turned round: emitter in pad 3 (gate side), base in the middle, collector in the square pad. |
| L1 | 220 µH ("221"), shielded SMD power inductor on the back | Confirmed (photo of the built board) | Two pads about 5 × 14 mm, 9 mm apart: a 12 × 12 mm class part (CD1210 / SRR1260 size). The module it was copied from has 330 µH ("331"); the built board has 220 µH. For a new one: 220 µH, saturation current at least 1.2–1.5 A, DCR under 0.3 Ω (a 12 × 12 mm part such as SRR1260 or WE-PD 1260). A through-hole toroid on an iron-powder core (for example Micrometals -26 or -52) soldered onto the pads also works; keep the legs short and glue it down. **Tested:** the toroid from an old ready-made nixie HV board (about 40 turns of ≈ 0.5 mm wire, value not measured) gives 170 V on this board. |
| D1 | MUR160, DO-41 (600 V, 1 A, ultrafast) | Confirmed | Output diode from the MOSFET drain to 170 V. |
| D2 | 1N914, glass axial | Confirmed | Charges the MOSFET gate from pin 2. 1N4148 works the same. |
| R13, R14 | 2 × 1.2 Ω ("1R2") stacked on each, SMD | Confirmed | Current sense between 12 V and pin 7 / L1: four in parallel = 0.3 Ω, peak current limit 0.3 V / 0.3 Ω ≈ 1 A. Check that both sit between the same two nets. |
| R15 | 1 kΩ ("102"), SMD | Value confirmed | Probably the pull-down on pin 2 / base of Q2. |
| C4 | 220 µF 35 V electrolytic | Confirmed | 12 V input. |
| (no ref) | 680 pF 2 kV ceramic disc ("681 2KV") | Value confirmed | By D2 and U11. Most likely the timing capacitor on pin 3 (the module uses 680 pF there too). |
| C3 | 10 nF 2 kV ceramic disc ("103 2KV") | Confirmed | The scans show it from the feedback node (R16/R17/R18, U11 pin 5) to GND, not on the 170 V output. Check with a meter. |
| RV1 | 20 kΩ multi-turn trimmer ("W203", 3296W) | Confirmed | Sets the output voltage. Wiper and one end on GND: a variable resistor from R18 to GND. |
| C5–C14 | Electrolytics | Confirmed | Decoupling along the board. |
| Buttons | 2 momentary push buttons in the box | Confirmed | On U3: MIN to D4, HOUR to D0, a press pulls the line to GND. |

## 170 V supply

Copied from the module "Power supply by Valentines V2.0" (MC34063 + IRFD220 + 330 µH):

<img src="images/hv-module.jpg" alt="The module the supply was copied from" width="320">

![170 V supply](images/hv-supply.png)

Source: [`diagrams/hv-supply.py`](diagrams/hv-supply.py) (needs `schemdraw`).

How it works: the MC34063 switches its output transistor (pin 2) at about 30–40 kHz, set by the
680 pF on pin 3. Pin 2 charges the MOSFET gate through D2. When it turns off, the pull-down pulls the
base of Q2 low and Q2 empties the gate quickly. The feedback divider holds pin 5 at 1.25 V:
Vout = 1.25 V × (1 + R16 / Rlow), with Rlow = R17 ∥ (R18 + RV1).

The divider resistors are SMD parts soldered in series on the through-hole pads, so each one sees
only part of the 170 V:

| Ref | Made of | Total |
|---|---|---|
| R16 (top, from D1 to FB) | 220 k + 33 k + 220 k ("224", "333", "224") | 473 kΩ |
| R17 | 6.8 k + 130 + 6.8 k ("682", "131", "682") | 13.73 kΩ |
| R18 | 2 k + 2 k ("202", "202") | 4 kΩ |

RV1 is a 20 kΩ multi-turn trimmer ("W203", 3296W). R17 ∥ R18 alone is 3.10 kΩ, which gives 192 V
with RV1 at zero; RV1 at 20 kΩ gives about 69 V. 170 V needs Rlow = 3.50 kΩ, that is RV1 at only
about 0.7 kΩ, roughly one turn from the end, so the setting is touchy. The divider draws 0.36 mA and
R16 about 60 mW in all.

**Through-hole values for a new board** (same pads, 170 V in the middle of the range):

| Ref | Value | Colour bands | Note |
|---|---|---|---|
| R16 | 470 kΩ, 1/4 W metal film | yellow violet yellow gold | 170 V is within a 1/4 W resistor's 250 V rating; 47 mW. |
| R17 | not fitted | | |
| R18 | 3.0 kΩ (or 3.3 kΩ) | orange black red gold | |
| RV1 | 1 kΩ 3296W ("102") | | |

With 3.0 kΩ + 1 kΩ the range is about 148–197 V and 170 V sits near the middle (RV1 ≈ 0.48 kΩ).
With 3.3 kΩ it is 138–180 V and 170 V needs RV1 ≈ 0.18 kΩ. Set RV1 to its highest resistance before
the first power-up, so the output starts low.

![The 170 V and 12 V sense dividers](images/sense-dividers.png)

Source: [`diagrams/sense-dividers.py`](diagrams/sense-dividers.py) (needs `schemdraw`).

![The same as through-hole parts with colour bands](images/sense-parts.png)

Source: [`diagrams/sense-parts.py`](diagrams/sense-parts.py) (needs `matplotlib`).

The values in the schematic that are known: 300 Ω, 680 pF, 0.1 µF, 220 µH (L1), IRFD220, MC34063, D2 (1N914)
and C4 (220 µF). R15 (1 kΩ) is probably the pull-down. R13 and R14 (two 1.2 Ω stacked on each) are drawn as the
current sense in series with L1, the usual MC34063 layout; pin 7 measures the drop across them.
Everything else is from the usual MC34063 nixie design and must be checked.

## Repairs on the built board

<img src="images/u13-bodge.jpg" alt="U13 replaced by a DIP-14 with wires" width="320"> <img src="images/drivers.jpg" alt="TPIC6B595 drivers" width="420">

* **U13** is gone. A DIP-14 sits on top, and a small adapter board with wires to the old pads. The
  DIP is an SN74HCT04N (TI): for the new board use the same chip in SOIC-14, SN74HCT04D, straight on
  the U13 pads, or the DIP on wires again.
* **Two through-hole resistors** were added: one between NX2 and NX3, one by NX4.

The built clock, from below:

<img src="images/assembled.jpg" alt="The built clock" width="600">

## Soldering a second board

1. **The 170 V supply first:** U11, Q1, Q2, D1, D2, L1, RV1 and the capacitors. Power it from a
   current-limited 12 V supply, without tubes and drivers. Set RV1 to about 170 V. Watch Q1: it should
   not get hot without load.
2. **5 V:** U4 and its capacitors. Check 5 V before going on.
3. **Drivers:** U5–U10 and U12, then U13 (or the same fix as on the built board).
4. **Modules:** NodeMCU and RTC module. The ZS-042 charges its cell through a 200 Ω resistor and a
   diode. With a normal CR2032 (not LIR2032), remove the diode or the resistor marked "201".
5. **Tubes last**, with 22 kΩ anode resistors (about 1.4 mA per tube) and 100 kΩ for the dots.

## Perfboard adapter (XIAO ESP32-C6 + SN74HCT04N)

A hand-wired adapter: a perfboard with two 1×15 pin headers (columns 1 and 10, rows A–O) that
go into the NodeMCU sockets, a XIAO ESP32-C6, the SN74HCT04N as level shifter, a 1N5819 and a
100 nF capacitor. U13 is left out on the main board and its pads are bridged 13–12, 11–10 and 9–8.

![Perfboard adapter](images/perfboard-adapter.png)

Source: [`diagrams/perfboard.py`](diagrams/perfboard.py) (needs `matplotlib`). The component side
is drawn as the main board's back looks with the D0/A0 end up, so it matches the sockets.

Placement: the XIAO turned 180° (USB-C down) from 3A to 9G, the 74HCT04 from 4I to 7O with the
notch down (pin 14 in 4O, next to VIN), an SS16 Schottky (SMA) on the solder side across 3H–3J (band
in 3H, next to XIAO 5V in 3G; anode in 3J) and the 100 nF ceramic in 2N–2O. A 1N5819 or another Schottky works too; a
silicon diode such as MUR140 also works but gives the XIAO about 0.4 V less. Not a 1N914 (too weak) or a low-voltage zener (it would
conduct backwards from USB). XIAO D6, D5, D4 and D2 sit right next to NodeMCU D0, D1, D2 and D4, so
those are solder bridges. Most wires run on the component side: each end goes down through the free
hole just inside the pin it belongs to and is bridged to the pin on the solder side; SER (8K–4B), RCK
(4C–8M) and SRCK (6O–4D) run under the XIAO this way. On the solder side run 3V3, the 74HCT04's GND, the
170 V sense (1A to 8G, bridged to D0 in 9G) and the 12 V sense (1B to 8F, bridged to D1 in 9F);
3V3 and the sense wires cross each other, so use insulated wire. The
main board's empty RSV socket pin 1B carries the 12 V sense.
XIAO pins used by the firmware:

| Signal | XIAO pin | GPIO |
|---|---|---|
| HOUR button and RTC SQW (NodeMCU D0) | D6 | 16 |
| MIN button (NodeMCU D4) | D2 | 2 |
| RTC SCL (NodeMCU D1) | D5 | 23 |
| RTC SDA (NodeMCU D2) | D4 | 22 |
| 3.3 V for the RTC and the buttons (NodeMCU 3V3 on the right, next to D4) | 3V3 | |
| 170 V sense: 2 MΩ from R12 (170 V end) and 22 kΩ ∥ 100 nF to GND (C14 −), midpoint to the empty A0 socket pin | D0 | 0 |
| 12 V input sense: 82 kΩ from 12 V and 8.2 kΩ ∥ 100 nF to GND on the main board, midpoint to the empty RSV socket pin (1B) | D1 | 1 |
| SER, through 74HCT04 gate 5→6 (NodeMCU D6) | D8 | 19 |
| RCK, through gate 3→4 (NodeMCU D7) | D9 | 20 |
| SRCK, through gate 1→2 (NodeMCU D8) | D10 | 18 |

SER, RCK and SRCK arrive inverted at the drivers.

**A clock that keeps its glued-on U13 replacement:** leave out the 74HCT04 and the 100 nF on the
perfboard and wire XIAO D8, D9 and D10 straight to NodeMCU D6, D7 and D8 (where the dashed wires end).
On the second clock that chip does not invert, so turn off *Inverted driver signals* (Display, on the
clock's own page, firmware 2.2.2 and later). With it on, every digit lights except the one that
should. The setting is stored on the XIAO and survives updates.

## Still to find out

* How G and SRCLR are tied. (U13's outputs are measured: pin 12 (D8) SRCK, pin 10 (D7) RCK,
  pin 8 (D6) SER IN.)
  The drivers get D6, D7 and D8 through U13. The RTC (U2) is on D1 = SCL and D2 = SDA, the
  buttons (U3) on D4 = MIN and D0 = HOUR, and the RTC's SQW is on D0 too. U2 and U3 are numbered
  from the square pad.
* The value of the output capacitors.
* The old firmware, if it still exists somewhere.

<img src="images/rtc-module.jpg" alt="DS3231 module ZS-042" width="320">

## U13: level shifter

![U13 level shifter](images/level-shifter.png)

Source: [`diagrams/level-shifter.py`](diagrams/level-shifter.py).

Traced from the photo of the bare board. U13 has the 7404 / 7414 pinout: inputs and outputs
alternate down the right-hand side (pins 8–14), and the NodeMCU drives pins 13, 11 and 9 from
D8, D7 and D6. Their outputs, pins 12, 10 and 8, go through vias to the drivers. On the left side
pins 1, 3 and 5 (unused inputs) are joined, and pins 2, 4 and 6 are free. Only three signals go to
the TPIC6B595s, so SER, SRCK and RCK are switched and G and SRCLR are fixed on the board.

The TPIC6B595 needs at least 0.85 × VCC = 4.25 V as a logic high at 5 V. An HCT or AHCT part at
5 V accepts 3.3 V as high, so a **74HCT04 or 74AHCT04** fits (a plain 74HC04 needs 3.5 V in and may
be why U13 was replaced on the built board). A '04 inverts: the firmware sends inverted data and
clocks. The DIP-14 on the built board is an SN74HCT04N, which confirms the choice.

**Check on the bare board before soldering:** pin 7 to GND, pin 14 to 5 V, and whether pins 1, 3
and 5 go to 5 V or GND.

**With the perfboard adapter, leave U13 out** and bridge pins 13–12, 11–10 and 9–8: the
74HCT04 on the perfboard shifts D6, D7 and D8 to 5 V instead (see
[Perfboard adapter](#perfboard-adapter-xiao-esp32-c6--sn74hct04n)).

## KiCad project (reconstructed)

`kicad/` holds a KiCad 10 schematic and board rebuilt from the photos of the bare board: parts at
their measured places, signals drawn as wires, the tracks routed anew. See
[kicad/README.md](kicad/README.md) for which nets are traced and which are assumed.

## Drawings from the bare boards

Both sides straightened from the photo, the back seen through from the front (same frame):

<img src="images/bare-front.jpg" alt="Front, tube side" width="600">
<img src="images/bare-back-xray.jpg" alt="Back, seen through from the front" width="600">

Placement, measured from those photos (±1 mm). Source: [`diagrams/placement.py`](diagrams/placement.py).

![Placement](images/placement.png)

* The board is about 185 × 55 mm with four corner holes and one in the middle.
* Front: tubes, the seven TPIC6B595s, U13 and the small resistors. Back: NodeMCU, U2, the 7805,
  the whole 170 V supply and the electrolytics.
* The NodeMCU sits with its antenna towards the bottom edge, D pins on the right (seen from the
  front). D6, D7 and D8 go to U13 on the front.
* L1 is a 220 µH SMD inductor on the back (see the parts table), not the 330 µH one from the module.
  A toroid from an old nixie HV board on the L1 pads also gives 170 V.

## Notes for the XIAO ESP32-C6

The perfboard adapter above is the way to replace the NodeMCU; everything on it is through-hole.

* **The RTC module's pull-ups:** the ZS-042 has 4.7 kΩ pull-ups on SDA and SCL to its own VCC. The
  board feeds U2 from 3.3 V, so SDA and SCL stay at 3.3 V, which the ESP32-C6 handles.
* **Button pull-ups:** the buttons pull MIN and HOUR to GND and the board has no pull-up resistors
  for them; HOUR only has the RTC module's pull-up on SQW. Turn on the ESP32-C6's internal pull-ups
  on XIAO D2 (MIN) and D6 (HOUR) in the firmware.
* **A0** is not connected.
* **Firmware:** the old ESP8266 firmware will not run; the ESP32-C6 runs the Rust firmware in
  [`firmware/`](firmware/).
