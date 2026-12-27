# Hardware

Draft schematic, used as the basis for the KiCad drawing. Values marked "candidate" must be checked
against the datasheet before ordering.

## Block diagram

![Block diagram](images/block-diagram.png)

The source is [`diagrams/block-diagram.puml`](diagrams/block-diagram.puml) (PlantUML). Render it with
`java -jar plantuml.jar -tpng docs/diagrams/block-diagram.puml -o ../images`.

## Why at least 12 V

* The 170 V boost has a ratio of about 14× from 12 V, but 34× from 5 V. With 12 V or more, both
  efficiency and peak current stay manageable.
* Firmware switches HV on only when VBUS has been ≥ 11.2 V for 1 s. HV is switched off immediately
  below 10.8 V or above 22 V (`core/src/power.rs`).

## USB-C and PD: STUSB4500

[STUSB4500QTR](https://www.st.com/resource/en/datasheet/stusb4500.pdf) (QFN-24, 4 × 4 mm) from ST, connected according to the reference schematic in datasheet DS12499:

* **Input protection:** J1 VBUS (net `VBUS_IN`) → **F1 polyfuse** (1812, about 0.5 A hold current, at
  least 24 V) → `VBUS` with **TVS D1 (SMAJ24CA, bidirectional)** and C1/C2. The fuse sits before the TVS,
  so it trips if the TVS conducts on overvoltage or the boost shorts, instead of traces burning. The
  clock draws about 0.2 A at 12 V.

* **VDD** and **VBUS_VS_DISCH** go to VBUS. **VSYS** goes to GND, because it is not used.
* **VREG_1V2** and **VREG_2V7** get 1 µF each.
* **DISCH** goes to VBUS through 1 kΩ (internal discharge, max 500 mA).
* **CC1DB/CC2DB** are connected to CC1/CC2 (dead battery support).
* **RESET**, **ADDR0** and **ADDR1** go to GND, which gives I2C address **0x28**.
* **ALERT** goes to P0.24 with a 10 kΩ pull-up.
* VBUS_EN_SNK, POWER_OK2/3, ATTACH, GPIO and A_B_SIDE are not used. There is no load switch, so
  VBUS goes straight to the supplies (5 V before negotiation is safe: HV is off).

The negotiation (`firmware/src/stusb4500.rs` and `power_task` in `main.rs`):

1. Firmware writes the sink PDOs **PDO3 = 20 V / 0.5 A** and **PDO2 = 15 V / 0.5 A**, and sends a
   soft reset. The STUSB4500 tries PDO3 first. The highest possible voltage is preferred: the boost
   gets a lower duty cycle (about 35 % at 20 V versus about 60 % at 12 V) and less input current.
   Everything on VBUS is rated for 20 V (35–50 V capacitors, SMAJ24CA, [LT3757](https://www.analog.com/media/en/technical-documentation/data-sheets/lt3757-3757a.pdf) 40 V, HT7533 30 V,
   [78L05](https://www.lcsc.com/product-detail/C71136.html) 30 V). The LDOs dissipate about 0.45 W together at 20 V (see "Power supplies").
2. The charger answers with Source_Capabilities. ALERT goes low, and firmware reads the message from
   the RX buffer. This must happen within **about 3 ms**, before the next message overwrites it.
3. If the charger has neither 20 nor 15 V, but has 12 V, PDO3 is rewritten to 12 V and negotiated
   again. When a new charger is connected, PDO3 is set back to 20 V.
   If it offers nothing ≥ 12 V, HV stays off.
4. The contract is read from the RDO register (0x91) and shown on the web page.

Before the MCU has started, the chip uses its factory settings from NVM. They are harmless, because
HV is off until firmware switches it on.

## USB programming and reset

* **J1 is a vertical ("top entry") USB-C** (G-Switch GT-USB-7051A) on the component side, with the
  opening facing down into the air space in the box. See "Enclosure and mounting".
* **D+/D-** from the USB-C (A6/B6, A7/B7) go via the ESD protection **[USBLC6-2SC6](https://www.st.com/resource/en/datasheet/usblc6-2.pdf)** (U7) to the nRF
  module's D+/D-.
* The nRF's **VBUS** pin (the USB PHY) is rated for max 5.5 V, while USB VBUS is 12–20 V after PD
  negotiation. It therefore gets **5 V from the 78L05** (U3). The same 5 V supplies the VBUS pin on
  the USBLC6, the level shifter and the TPIC6B595s.
* **SW1** (reset button, XKB TS-1187A-B-A-B, SMD 5.1 × 5.1 mm, LCSC C318884, basic part, mounted by
  JLCPCB) between NRESET (P0.18) and GND. A double press starts the bootloader in USB DFU mode
  (`dfu-util`). The button is on the component side, so it can be reached from below in the box.
* Bootloader (embassy-boot), memory map and procedure are described in `firmware/boot/README.md`.

## Power supplies

| Rail | Choice | Notes |
|---|---|---|
| 3.3 V | **[HT7533-1](https://www.lcsc.com/product-detail/C14289.html)** (U2, Holtek, linear, SOT-89, LCSC C14289, basic part), straight from VBUS. Max 30 V in, 100 mA. C5 10 µF in, C7/C8 2 × 22 µF out | nRF, [RV-3032](https://www.microcrystal.com/fileadmin/Media/Products/RTC/Datasheet/RV-3032-C7.pdf), I2C pull-ups, about 20 mA. Dissipation about 0.33 W at 20 V. The heat tab (pin 2) is VIN, so it sits in its own VBUS copper area on F.Cu (`VBUS_U2_KJOL`) together with C5 |
| 5 V | **78L05** (U3, UTC 78L05G-AB3-R, SOT-89, LCSC C71136, basic part). C9 1 µF in, C10 2.2 µF out | Max 30 V in, 100 mA. For the [CD40109B](https://www.ti.com/lit/ds/symlink/cd40109b.pdf) (VDD), the TPIC6B595s and nRF VBUS; the total load is a few mA, dissipation about 0.1 W. The heat tab is GND |
| 170 V | Boost controller with an EN pin for 12–20 V in, e.g. [LM3478](https://www.ti.com/lit/ds/symlink/lm3478.pdf)/[LM3481](https://www.ti.com/lit/ds/symlink/lm3481.pdf) or LT3757 (candidates) | See below |

3.3 V and 5 V are linear (2026-11-16). Earlier, 3.3 V was a buck ([AP63200](https://www.diodes.com/assets/Datasheets/AP63200-AP63201-AP63203-AP63205.pdf) + 6.8 µH) and 5 V an
[LP2951](https://www.ti.com/lit/ds/symlink/lp2951.pdf). The change removes three extended parts at JLCPCB (U2, L1, U3) and four small parts (C6,
R37, R38, C29). It costs about 0.3 W extra dissipation at 20 V in, out of about 2.5 W total. JLCPCB
has no power inductors in the basic library, so a buck always brings an extended inductor with it.

### 170 V boost

* MOSFET: **Infineon [IPD60R1K0CE](https://www.lcsc.com/product-detail/C536805.html)** (650 V CoolMOS CE, DPAK, 1 Ω, Qg about 13 nC, Vgs(th) max 3.5 V).
  Chosen because JLCPCB has it in stock; at about 0.3 A RMS, 1 Ω gives only about 0.1 W dissipation.
  The LT3757 gives about 7 V gate drive, which switches it fully on. Other ≥ 400 V types in DPAK with low Qg also work.
* **Frequency about 94 kHz (R3 = 150 kΩ, basic part; 140 kΩ gave 100 kHz).** The LT3757 has a 220 ns
  minimum off time, so the maximum duty cycle is 1 − 220 ns × f: 93.4 % at 300 kHz and 97.9 % at
  94 kHz. From 12 V to 170 V, a boost in continuous conduction mode (CCM) needs about 94 %, which is
  more than 300 kHz allows. At about 94 kHz and L2 = 100 µH, the boost runs in discontinuous mode
  (DCM) all the way down to 11.4 V in, with about 64 % duty cycle. This assumes a 14 mA load
  (4 tubes + dividers + margin) and 85 % efficiency.
* **R5 = 0.1 Ω** (1206, 250 mW, basic part; the dissipation is only about 15 mW). The datasheet sets
  R = 80 mV / I_peak (20 % margin to the 100 mV minimum threshold). At 94 kHz the peak current is
  about 0.77 A, so 0.1 Ω gives 0.8 A at 80 mV and a current limit of about 1.1 A at 110 mV. That is
  well below the saturation current of L2. L2 is the **SMDRI127-101MT** (SXN, shielded ferrite,
  12.3 × 12.3 × 8.0 mm, 100 µH, DCR 0.22 Ω, Isat 3.5 A, Irms 1.7 A). The
  compensation (R4/C14/C13) must be tuned on the bench.
* Fast diode for ≥ 400 V (US1M, 1000 V, basic part at JLCPCB). Inductor 47–100 µH with saturation > 1 A.
* **Output capacitor C16: 1 µF 250 V film capacitor** (Panasonic ECQ-E2105KF, polyester, 15 mm pin
  spacing, LCSC C178438). C16 has an extra GND hole 27.5 mm from the +170V pin (marked "27,5"), so a
  larger film capacitor with 27.5 mm pin spacing also fits, e.g. TDK B32924C3684M (0.68 µF X2, about
  31.5 × 11 × 20 mm). It covers C30 and the edge of U12, so mount it 2–3 mm above the board. Chosen
  for lifetime: film does not dry out like electrolytics, and sings much less than ceramic. At about
  94 kHz and 14 mA the ripple is about 0.16 V. It sits on the component side between N2 and N3, with
  pin 1 directly on the 170 V trace on In1. It is about 22 mm to D2, so C17 (100 nF) should sit at D2
  and take the fast current pulses. The HV_BL dimming (1 kHz by default, 100–2000 Hz from the app) gives a few volts of ripple on 170 V
  with 1 µF. It is harmless, but if you want it smoother, the PWM frequency can be raised.
* Feedback: 170 V → the controller's reference. Four series resistors, all basic parts at JLCPCB:
  R6 and R7 470 kΩ (0805, about 72 V each, below 150 V for 0805), R8 100 kΩ (1206) and R9 68 kΩ
  (0805), 1108 kΩ in total.
* **Adjustable 170 V (PWM into FBX):** R10 (12 kΩ 1 %) and R38 (100 kΩ 1 %) sit in parallel from FBX
  to GND, 10.7 kΩ in total. The nRF outputs a PWM on HV_PWM (P0.28, PWM1, 16 kHz), filtered in two RC
  stages, R37/C18 and R43/C29 (10 kΩ and 1 µF each), to a DC voltage Vc of 0–3.3 V. Vc drives current
  into FBX through R11 (56 kΩ 1 %, 0603). The filter resistors are in series, so Ri is effectively
  76 kΩ. The LT3757 holds FBX at 1.6 V:
  Vout = 1.6 V + 1108k × (1.6 V / 10.7k + (1.6 V − Vc) / 76k).
  * **High Vc gives low voltage.** 0 % (pin low) gives the ceiling, about 190 V. 100 % gives about
    142 V, and a floating pin (Vc ≈ 1.6 V) gives about 167 V. One step (of 1000) is about 0.048 V.
  * **The ceiling is set by the resistors:** about 190 V, worst case about 196 V with 1 % resistors
    and the FBX tolerance, whatever the firmware does. That is well below 250 V (C16). The firmware
    never asks for more than 185 V and never below 145 V (the floor is about 142 V at 100 % duty;
    below about 150 V some digits may fail to light).
  * **Soft start:** HV_EN has a pulldown, so the boost is off while the nRF is in reset, whatever
    HV_PWM does. The firmware sets the PWM to 100 % (about 142 V) before HV_EN goes high, and ramps the
    duty towards the setpoint by at most 50 steps per 200 ms (about 2.5 s to 170 V). A disabled PWM
    idles high.
  * **Fallback without PWM control:** lift R11 (56 kΩ, 0603 at FBX). This disconnects the PWM
    injection, and the rail stays fixed at about 167 V (1.6 V + 1108k × 1.6 V / 10.7k) whatever the
    firmware does. To set the voltage by hand, a trimpot (for example 100 kΩ) can be soldered with
    wires from the FBX side of R11 to GND; lower resistance gives higher voltage, so start at max. The
    manual trimpot (RV1) and jumper (JP1) from earlier revisions were removed with the PWM solution.
  * **Ripple:** each RC stage has its corner at 16 Hz and attenuates 16 kHz about 1000 times. Two
    stages (with some loss because they load each other) give well under 1 mV on the rail, far below
    the ripple from the boost itself (about 0.16 V). The filter takes about 30 ms to follow a change,
    much faster than the regulation loop (200 ms).
  * All parts are basic parts at JLCPCB. The model and tests are in `core/src/hv.rs`.
* **170V FEEDBACK (measuring the rail):** a separate divider from +170V to the nRF's AIN1 (P0.03):
  R12–R14 (3 × 1 MΩ 1 %, 1206, about 57 V each) over R15 (27 kΩ 1 %), with C19 (100 nF) across R15.
  170 V gives 1.52 V on the pin. The SAADC (3.6 V full scale, 12 bit) gives about 0.1 V resolution on
  the rail, and the 1 % resistors (basic parts) give about ±2 V accuracy; the closed loop regulates
  to the measured value, so the rail can be off by the same amount. The divider draws about 57 µA
  and also acts as a bleeder.
  * The firmware measures the rail every 200 ms and sends it to the web page (status bytes 12–13, see
    `docs/ble-protokoll.md`), where it is shown under "High voltage 170 V".
  * **Closed loop:** the PWM is set from the model (`core::hv::duty_for_mv`). When the ramp is done
    and HV has been on for 2 s, the firmware moves the setpoint every 200 ms by half the error from
    170 V (deadband ±0.2 V), using `core::hv::correction_step`. The correction is kept within ±10 V of
    the model, so a fault in the measurement divider cannot pull the rail far away. Readings outside
    120–200 V are ignored. The LT3757 regulates fast; the firmware only moves the setpoint slowly, so
    the loops do not fight each other. The ceiling (about 190 V) is still set by R10, R38 and R11.
  * On the board, the divider sits in a row to the right of R6 (the +170V end of R6–R9), with its own
    outline and the label "170V FEEDBACK" in the silkscreen.
    The intermediate nodes are in the HV net class (0.8 mm clearance).
* **Bleeder:** 1 MΩ across the output, so the 170 V discharges when the board is off.
* **HV_EN** (P0.22) must have a 100 kΩ pulldown, so HV is off while the MCU is in reset.

## Tube drivers: 6 × TPIC6B595 and level shifter

The [HV5622](https://www.microchip.com/en-us/product/HV5622) (the first choice) is not in stock at JLCPCB. The **[TPIC6B595](https://www.ti.com/lit/ds/symlink/tpic6b595.pdf)** (TI, SOIC-20 wide, LCSC
C7094) is in stock and mounted by JLCPCB. It is the same approach as EEVblog's "uNixie".

* **The outputs are 50 V / 150 mA open drain**, with a built-in clamp (zener between drain and gate)
  around 50 V. An unlit cathode floats up to the clamp, so anode–cathode is about 120 V, which is
  below the striking voltage. The clamp only conducts a few µA. This is outside the 50 V limit in the
  datasheet, but it is common practice and works in many clocks.
  * **EEVblog forum:** a thread about "fuzzy digits" with TPIC6B595 at 180 V ended with the fault being
    tube pins that were not soldered. A lower anode voltage (160 V) also helped. This design has
    adjustable HV (PWM into FBX), so the voltage can be lowered if unlit digits glow faintly.
  * The digit current (about 2.5 mA) is far below 150 mA per output.
* **5 V logic:** VIH is at least 0.85 × VCC = 4.25 V, so the nRF's 3.3 V is not enough. A CD40109B
  (four channels, low → high) takes SCK, DIN, LE and BL with VCC = 3.3 V and VDD = 5 V. The ENABLE
  inputs are tied to the VCC side.
* **5 V** comes from U3 (78L05), the same LDO that supplies the nRF's VBUS. Earlier the logic had its
  own adjustable LP2951 (11.4 V for the HV5622, then 5.05 V), but it has been removed: the TPICs and
  the level shifter draw only a few mA.
* **The chain:** U10 → U11 → … → U15 (SER OUT → SER IN). SRCK, RCK and G are shared. SRCLR is tied
  to 5 V. Each chip has 100 nF (C27, C28, C30–C33) at VCC.
* **Control:** data is shifted in on the **rising** SRCK edge (SPI mode 0, 500 kHz). A pulse on RCK
  (LE) copies to the outputs. **G (BL) is active low**: high blanks everything, and PWM on G sets the
  brightness.
* **100 kΩ pullup on BL** (R24, to 3.3 V) and a pulldown on LE (R23), so G is high and the tubes are
  blank while the MCU is in reset.
* **Placement:** all six sit on the **component side (F)**, in a row along the bottom edge
  (y ≈ 90.5), rotated so the pin rows are vertical. U10, U12, U13 and U15 sit directly below their
  tubes (N4, N3, N2, N1). U11 sits between N4 and N3, and U14 between N2 and N1. Each chip has its
  decoupling right next to it.
* **Straight cathode traces, no traces between the tube pins.** Each cathode runs in a straight
  trace on F.Cu from the tube pin down to the driver, with 45° corners and 0.5 mm between traces:
  * **N1 and N2** (U13 and U15 directly below the tubes, U14 between): the four lowest cathodes
    (K4–K7) go straight down into the channel between the pin rows of the chip below the tube and
    into one row. The cathodes on the side (K8, K9, K0 and K1, K2, K3) and the decimal point on the
    same side go horizontally out from the tube and down outside the chips, to the other row on the
    chip below the tube and to the row on U14 that faces the tube. The order in each group is chosen
    so no traces cross (all 24 variants were tried, and the shortest crossing-free one was chosen).
  * **N3 and N4** (U10, U11 and U12 sit to the right of the tubes, placement 2026-11-15): the traces
    run as a bundle with 0.5 mm spacing and 45° corners. N4 routes eight cathodes into the channel
    under U10 (the left side of the tube around the bottom, so the lowest ones), and K1–K3 and the
    left point above U10, under the level shifter U9 and down to the left row on U11. N3 routes the
    left side (K8, K9, K0 and the right point) straight down into the channel under U11 to the right
    row, and the other eight into the channel under U12. The paths to the right row on U12 run under
    the current sense resistor R5.
  * Inside the pin circle of each tube there is a keepout zone for traces and vias on all four layers
    (`INGEN_SPOR_N1`–`N4`, r = 4.5 mm, `add_pin_ring_keepouts()` in `gen_pcb.py`).
  The mapping is in `TPIC_MAP` in `hardware/tools/gen_schematic.py`, and the firmware translates with
  `DIGIT_OUTPUT`/`DP_OUTPUT` in `core/src/display.rs`. The two must match.
* The cathode resistors for the decimal points (R26/R27, R29/R30, R32/R33 and R35/R36) sit above each
  tube, on either side of the anode resistor and directly above the point pins (2 and 13).

| Chip | DRAIN0 | DRAIN1 | DRAIN2 | DRAIN3 | DRAIN4 | DRAIN5 | DRAIN6 | DRAIN7 |
|---|---|---|---|---|---|---|---|---|
| U10 | N4 7 | N4 6 | N4 5 | N4 4 | N4 right point | N4 0 | N4 9 | N4 8 |
| U11 | N3 right point | N3 0 | N3 9 | N3 8 | N4 left point | N4 1 | N4 2 | N4 3 |
| U12 | N3 3 | N3 2 | N3 1 | N3 left point | N3 7 | N3 6 | N3 5 | N3 4 |
| U13 | N2 7 | N2 6 | N2 5 | N2 4 | N2 8 | N2 9 | N2 0 | N2 right point |
| U14 | N1 8 | N1 9 | N1 0 | N1 right point | N2 left point | N2 1 | N2 2 | N2 3 |
| U15 | N1 left point | N1 1 | N1 2 | N1 3 | N1 7 | N1 6 | N1 5 | N1 4 |

## IN-14

* Anode resistor **14.7 kΩ** from 170 V to each anode: 10 kΩ (R25, R28, R31, R34) and 4.7 kΩ
  (R39–R42) in series, both 1206 and basic parts at JLCPCB (15 kΩ in 1206 is only available as
  extended). The dissipation is about 60 mW in the 10k and 30 mW in the 4k7, and the intermediate net
  ANODEn_R is in the HV class. This gives about 1.7–2.5 mA, depending on the tube's maintaining
  voltage. Adjust for brightness and lifetime.
* **The decimal points** are made for about 0.3 mA, while the digits take about 2.5 mA. Without its
  own resistor the point shares the anode resistor with the digit, and then draws too much current
  (the point gets too bright and wears faster). Each point therefore has an **82 kΩ cathode
  resistor** (R26/R27, R29/R30, R32/R33 and R35/R36) between the TPIC6B595 output and the tube (0603,
  75 V; the voltage across it is below about 45 V). This gives about 25 V drop at 0.3 mA. Adjust for
  brightness, typically 47–100 kΩ.
* **Pin order** (tube-tester.com, seen from below, clockwise from the mark in the glass base):
  1 anode, 2 left point (PL), 3–11 digits 1–9, 12 digit 0, 13 right point (PR). Pins 7 and 8 face the
  front. On the board, 7/8 face the lower long edge (+y in KiCad).
* Power budget: 4 × 2.5 mA × 170 V ≈ 1.7 W. With the boost (~85 %) and logic this becomes
  **about 2.5 W, i.e. ≈ 0.2 A at 12 V**. The firmware requires a PDO of at least 0.5 A.
  * **Measured** (2026-12-14, USB meter, 20 V in, 170–172 V rail):

    | Display | Meter | Web page estimate |
    |---|---|---|
    | All tubes off (HV on) | 0.00 A (under 5 mA) | 0.1 W |
    | Four digits, 50 % brightness | about 0.9 W (40–50 mA) | 0.89 W |
    | Four digits, 100 % brightness | 2.2–2.3 W (100–110 mA) | 2.28 W |

    The logic and the idle boost draw almost nothing. The tube current follows
    (V_hv − 136 V) / 14.7 kΩ ≈ 2.3 mA per tube times the PWM duty, as calculated above, plus about
    0.38 mA per lit tube at any brightness (probably the tube striking again on every 1 kHz PWM
    pulse). At 12 V in, 100 % is about 0.19 A.

## RTC: RV-3032-C7

* Micro Crystal **RV-3032-C7** (temperature compensated, ±2.5 ppm), I2C **0x51**. Changed from the
  RV-3028-C7, which JLCPCB did not have in stock. The package is the same (C7, footprint
  `MicroCrystal_C7_SON-8`), but the pinout differs: 1 VBACKUP, 2 SDA, 3 INT, 4 EVI, 5 VSS, 6 VDD,
  7 CLKOUT, 8 SCL. The symbol is in `nixie.kicad_sym` (made by `tools/gen_symbols.py`).
* **VBACKUP** is connected to a supercapacitor, **C23 = 0.22 F / 5.5 V** (coin type lying flat on the
  board, about Ø13.5 × 5.5 mm, 5 mm pin spacing).
* The firmware (`firmware/src/rv3032.rs`) sets EEPROM PMU (C0h) to 0x66: Level Switching Mode,
  trickle charging from the built-in charge pump at **3.0 V** through **2 kΩ** (minus about 0.25 V
  across the Schottky diode), and CLKOUT off. The backup current is about 160 nA, so 0.22 F keeps time
  for about 3–4 weeks without power (the RV-3028 used 45 nA).
  With 2 kΩ (τ ≈ 7 min) the capacitor holds the time after about 5 minutes with power and is full
  after about 35 minutes. Firmware before 1.8 used 7 kΩ (τ ≈ 26 min, about 2 hours to full).
* The settings are stored in the user EEPROM (CBh–EAh). The manual requires backup switchover to be
  disabled (BSM = 00 in the RAM mirror) while the EEPROM is read or written, so the driver does that
  temporarily.
* INT goes to P0.06 (not used yet).
* I2C pull-ups: 4.7 kΩ to 3.3 V.

## nRF52840 module

Chosen: **Ebyte [E73-2G4M08S1CX](https://www.cdebyte.com/products/E73-2G4M08S1CX)** ([nRF52840](https://docs.nordicsemi.com/bundle/ps_nrf52840/page/keyfeatures_html5.html), 13 × 18 mm, IPEX connector for an external antenna, LCSC
C2764963). It replaced the Raytac MDBT50Q-U1MV2, which JLCPCB did not have in stock. The symbol and footprint are in `nixie.kicad_sym` and `nixie.pretty`
(made by `tools/gen_symbols.py` from the drawing in the user manual).
* **P0.27 does not exist** on the E73, so I2C SCL has moved to **P0.07**.
* **No 32.768 kHz crystal** in the module. BLE uses the internal RC oscillator (already selected in
  firmware), and the time comes from the RTC.
* DC/DC is not used (the firmware default), so the module needs no extra inductors. VDD and VDDH both
  go to 3.3 V (normal voltage mode), DCCH is left open.
* The module lies with the IPEX end towards the left board end (seen from above in KiCad) and over the
  antenna zone; that end has no pads.
The external antenna was chosen because the module sits about 10 mm below the aluminium plate, which
would heavily attenuate a built-in antenna. The antenna must be for 2.4 GHz with 50 Ω and a u.FL/IPEX
MHF1 connector (not MHF4), or a u.FL-to-SMA cable with an SMA antenna on the enclosure. A bare
nRF52840 chip with a PCB antenna was considered and rejected; the work is in `git stash`. Avoid
P0.09/P0.10 (NFC) and P0.18 (reset).

**Buttons for hours and minutes:** BTN_HOUR is P1.10 (module pad 2) and BTN_MIN is P0.29 (pad 8),
both switched to GND. Board v1.1 has them on the board: SW2 (MIN, between U11 and U12) and SW3
(HOUR, between U13 and U14), the same TS-1187A as RESET, and J4 (1×3 2.54 mm next to C27: 1 HOUR,
2 GND, 3 MIN, pin 1 at the top) for the external button board below. Board v1.0 has neither, so
there the buttons use the castellated pads 2, 5 (GND) and 8 through the e73-breakout board below;
pads 3 (170V_FEEDBACK), 4 (HV_PWM) and 7 (VBUS_SENSE) in between are left alone. The firmware turns on the internal pull-ups and debounces, so no other parts
are needed. A short press steps the hour or minute (seconds go to 0), holding keeps stepping and
speeds up after 3 s, and holding both for 3 s runs the long cathode-cleaning (ACP) round. The other free
edge pads, 1 (P1.11), 6 (P1.13), 9 (P0.31), 10 (P0.30), 15 (P0.05) and 17 (P1.09), go to the
expansion header J5 on v1.1 (on v1.0 to J4 on the e73-breakout). Pads 11 and 13 are the 32 kHz
crystal and 41/43 are NFC.

**Expansion header J5 (v1.1):** 2×5 1.27 mm to the right of the level shifter U9: 1 3V3, 2 GND,
3 P1.11, 4 P1.13, 5 P0.31 (AIN7), 6 P0.30 (AIN6), 7 P0.05 (AIN3), 8 P1.09, 9 5V, 10 GND.

Two small boards in [`hardware/buttons`](../hardware/buttons), both routed on the top copper only
(the bottom has nothing but the plated holes), made by
[`gen_buttons.py`](../hardware/buttons/tools/gen_buttons.py) (Gerber zips in `production/`):

* **e73-breakout** (16.5 × 15.3 mm, the logo and J4's pinout in silkscreen) sits on top of the module.
  It stops short of the antenna end, so nothing covers the antenna.
  Two 1.27 mm single-row headers are soldered pointing down, plastic under the board: J1 (1×10) on
  pads 1–10 and J2 (1×8) on the outer pads 11, 13 … 25. The positions that must not get a pin have no hole
  and an X in the silkscreen on both sides ("X = pull pin" on the back): pads 3, 4 and 7 on J1 (170V_FEEDBACK, HV_PWM,
  VBUS_SENSE) and 11, 13, 23 and 25 on J2 (the 32 kHz crystal, 3V3 and DCCH). Pull those pins out of
  the strips before soldering; the strip will not go in otherwise. Trim the pins so they just reach the clock board and solder each tip
  to its pad and castellation. On top are J3 (1×3 2.54 mm, in the middle) for the buttons: 1 HOUR
  (pad 2, P1.10), 2 GND (pad 5), 3 MIN (pad 8, P0.29). With GND in the middle a cable turned round
  only swaps the two buttons; and J4 (2×4 2.54 mm) with the spare pins:
  1 P1.11, 2 GND, 3 P1.13, 4 3V3, 5 P0.30, 6 P1.09, 7 P0.31, 8 P0.05. P0.31, P0.30 and P0.05 can
  also be analog inputs (AIN7, AIN6, AIN3). Cut the solder tails of J3 and J4 flush under the board
  and put Kapton tape on the module shield, so nothing touches it. 
* **button-board** v1.0 (62 × 16.5 mm, logo between the switches, GND pour on the top): two Omron B3F-40xx through-hole switches (12 × 12 mm, terminals
  12.5 × 5.0 mm apart) 24 mm apart, turned so the 12.5 mm pairs run across the board. The switch
  holes are 1.2 × 3.2 mm plated slots (the peg holes are slotted too), so each switch can slide
  ±1 mm along the row before it is soldered. The 1×3 header (same pin order, HOUR GND MIN, pin 1 at the
  top) stands as a column on the back at the right end, between the MIN switch and the holes, with
  the pin names beside it on both sides, and
  there are four M3 holes, one in each corner, 55 mm apart left to right and 9.5 mm top to bottom.
* **buttons-panel** (77.3 × 16.5 mm): both boards in one panel for ordering as a single design, the
  breakout turned 90° beside the button board with a straight V-cut between them (the breakout's J4
  edge, 0.9 mm from the nearest copper). The corners at the cut are rounded too, so the cut starts
  in a small notch at each end. The cut line is in `buttons-panel-V-CUT.gbr` in the zip;
  ask for V-scoring on that line when ordering.

| Breakout, top | Button board, front | Button board, back |
|---|---|---|
| ![E73 breakout](../hardware/buttons/images/e73-breakout-top.png) | ![Button board front](../hardware/buttons/images/button-board-top.png) | ![Button board back](../hardware/buttons/images/button-board-bottom.png) |

| Signal | Pin | Notes |
|---|---|---|
| HV_SCK | P0.13 | SPIM2 → CD40109B |
| HV_DIN | P0.15 | SPIM2 MOSI → CD40109B |
| HV_LE | P0.17 | GPIO → CD40109B, 100k pulldown |
| HV_BL | P0.20 | PWM0, 100–2000 Hz (default 1 kHz) → CD40109B, 100k pulldown |
| HV_EN | P0.22 | Boost enable, 100k pulldown |
| HV_PWM | P0.28 | PWM1, 16 kHz → R37/C18 → R43/C29 → R11 → FBX (170 V adjustment) |
| PD_ALERT | P0.24 | STUSB4500 ALERT (10k pull-up) |
| I2C_SDA | P0.26 | TWIM0 |
| I2C_SCL | P0.07 | TWIM0 (P0.27 does not exist on the E73) |
| RTC_INT | P0.06 | RV-3032 INT |
| VBUS_SENSE | P0.02 / AIN0 | 100 kΩ / 10 kΩ + 100 nF |
| 170V_FEEDBACK | P0.03 / AIN1 | 3 × 1 MΩ / 27 kΩ (1 %) + 100 nF, measures the 170 V rail |
| USB D+/D- | D+/D- (module pins 35/34) | Via USBLC6-2SC6 to the USB-C |
| nRF VBUS | VBUS (module pin 32) | +5V from the 78L05 |
| NRESET | P0.18 | SW1 to GND, and the SWD connector |
| BTN_HOUR | P1.10 (module pad 2) | Button to GND, internal pull-up: SW3 and J4 pin 1 on v1.1; on v1.0 through the e73-breakout board |
| BTN_MIN | P0.29 (module pad 8) | Button to GND, internal pull-up: SW2 and J4 pin 3 on v1.1; on v1.0 through the e73-breakout board |
| EXP_* | P1.11, P1.13, P0.31, P0.30, P0.05, P1.09 | J5 (v1.1): 2×5 1.27 mm expansion header with 3V3, 5V and GND |
| SWDIO/SWDCLK | – | J2: standard ARM Cortex Debug header 2×5 1.27 mm (as on Nordic's DKs), on the component side |
| SWD 2.54 mm | – | J3: 1×5 2.54 mm for jumper wires from P20 on the nRF52 DK (PCA10040): 1 3V3 (VTG), 2 SWDIO, 3 SWDCLK, 4 NRESET, 5 GND. GND DETECT on the DK is connected to GND, and the board must have its own power. The pin names are in the silkscreen |

## PCB

![The PCB in 3D](../hardware/images/3d-perspektiv.png)

* KiCad 10, **180 × 48.5 mm**, **4 layers** (1.6 mm), **black solder mask**, white silkscreen and ENIG.
  * **Layer assignment:** **high voltage and supplies are only on the outer layers** (F.Cu and B.Cu),
    **signals on the inner ones** (In1.Cu and In2.Cu).
    * The HV class (+170V, ANODE*, HV_SW, HV_FB1–3 and HV_MAAL1–2) and the Power class (VBUS,
      VBUS_IN, +3V3, +5V, SW_3V3 and HV_ISENSE) are restricted to F.Cu and B.Cu in Freerouting
      (`HV_POWER_LAYERS` and `patch_dsn()` in `gen_pcb.py`).
    * The cathodes run straight from the drivers to the tubes on F.Cu (the component side).
    * GND pours on all four layers.
  * **GND is not routed with traces.** Each GND pad gets a short stub and a via (fanout) before
    routing, and **GND pours on all four layers** with stitching vias tie everything together at the
    end. All pads connect to the pours with **thermal spokes**. The exceptions are the exposed pads
    under U1 and U4, and the GND pins on U1 (0.5 mm pitch). Inside each tube (Ø 18.5 mm) there is
    **no GND pour** on any layer, because the pins go up to 170 V.
* The width is the tube diameter plus **15 mm on each side** (18.5 + 2 × 15 mm). The tubes are at
  **40 mm pitch** and **centred in both directions**: the board extends equally far on both sides of
  the tubes (90 mm from the centre, x = 65–245 in KiCad). The mounting holes (M3) are 4 mm from the
  edges (x = 69 and 241, y = 54 and 94.5).
* **All components are on the top (F), the tubes on the bottom (B).** The factory mounts all SMD parts
  on one side, and the through-hole parts are soldered by hand from the same side. The board is
  mounted **upside down** in the clock: the component side faces down into the box, and the tubes
  stand up. Placement seen from the tube side, as the clock stands (in KiCad, seen from above, left
  and right are swapped):
  * **Right end:** the nRF module (antenna towards the board end), STUSB4500, USB programming and
    VBUS measurement. The USB, I2C and SWD traces are short.
  * **Left end:** the 3.3 V regulator and RTC.
  * **Upper band:** the 170 V boost, close to the anode resistors above the tubes.
  * **Tube drivers:** the six TPIC6B595s with decoupling, at N4, between N4 and N3, and in a row
    under N2 and N1. The anode resistors sit directly above the anode pin.
  * **Below the tubes, from the left:** the 5 V LDO and the level shifter, which sits close to the
    nRF module. The signals between level shifter, drivers and nRF run on the inner layers.
* **Through-hole parts** are soldered by hand: J1 (vertical USB-C), J3 (SWD 1×5 2.54 mm), J2 (SWD
  header 2×5 1.27 mm, ARM pin order, for a standard 10-pin cable), on v1.1 J4 (buttons, 1×3
  2.54 mm) and J5 (expansion, 2×5 1.27 mm), C16 (1 µF 250 V film capacitor,
  18.5 × 7.4 mm) and C23 (supercapacitor) on the component side. The tubes are inserted from the
  bottom and soldered on the component side.
* **Mirrored board:** `gen_pcb.py` places and routes the board with the tubes on top and everything
  else on the bottom, and `gen_pcb.py snu` finally mirrors the whole board about the centre line
  (x = 155). Then the components end up on top and the tubes below, F.Cu and B.Cu swap places, and
  In1/In2 stay where they are. The coordinates in `gen_pcb.py` (FIXED, MANUELL, `usb_prerute`,
  `ANT_KEEPOUT_X`) refer to the board before mirroring; in the finished file x is mirrored
  (x' = 310 − x). U4 and the nRF module (U6) are flipped about the x axis instead of the y axis before
  mirroring, so GATE/INTVCC on U4 face Q1 and C15, and the antenna points towards the board end. R3
  and R10 have swapped places, so RT, SS and FBX leave U4 without crossing. The USB-C is drawn in the
  silkscreen on both sides.
* **Against humming:** a shielded inductor L2 (SMDRI127-101MT, ferrite core) and a film capacitor
  instead of a ceramic capacitor on 170 V (high-voltage X7R capacitors are piezoelectric and can "sing").
* **KiCad 10.** The project files are saved in the KiCad 10 format and cannot be opened in KiCad 9.
  The scripts that use pcbnew (`gen_pcb.py`, `blokker.py`, `silk.py`, `rute_rest.py` and
  `shake_route.py`) must be run with the Python that ships with KiCad 10. `gen_schematic.py` and
  `render.sh` use `kicad-cli`. With the AppImage from kicad.org (unpacked with
  `--appimage-extract`), three small wrapper scripts in `~/.local/bin` are enough: `kicad`,
  `kicad-cli` (`AppRun kicad-cli`) and `kicad-python` (`bin/python3.11`). All three set
  `KICAD10_SYMBOL_DIR`, `KICAD10_FOOTPRINT_DIR` and `KICAD10_3DMODEL_DIR` to `usr/share/kicad/…` in
  the AppImage. `tools/kicad_paths.py` finds the libraries the same way.
  Changes in KiCad 10 that the scripts account for:
  * Symbol libraries are folders (`.kicad_symdir`) with one file per symbol.
  * The shield pads on the USB-C (J1) are called `SH`, not `S1`.
  * `gen_pcb.py fotavtrykk` replaces footprints that differ from the library, but keeps placement,
    nets and texts. The pads on the SOT-363 (U5) have moved 0.05 mm inwards; the traces still hit,
    and DRC is clean.
  * The DRC parity check also checks the Datasheet field, so `sync_with_schematic` copies it from
    the schematic.
  * `render.sh` uses `--use-board-stackup-colors`, otherwise the board is green.
  * The model `Fuse_1812_4532Metric.step` (F1) is missing from the KiCad 10 library, so F1 does not
    show in the 3D images.
* The board is generated by `hardware/tools/gen_pcb.py` (placement, net classes, Freerouting with
  layer costs, ground pours and stitching vias). What Freerouting cannot do is routed with
  `hardware/tools/rute_rest.py`. `hardware/tools/shake_route.py` tries several variants.
* Changes to a finished, routed board:
  * `hardware/tools/rute_mer.py` locks all traces, lets the autorouter route what is missing, and
    unlocks again. It uses **fastroute** (a Rust port of Freerouting, same DSN/SES and options,
    without Java) if `fastroute` is in PATH, otherwise Freerouting when `FREEROUTING_JAR` is set.
    fastroute does not read `freerouting.json`, so the layer costs (see below) are added as
    `(autoroute_settings ...)` in the DSN (`add_layer_costs`). Freerouting 2.x rejects that block, so
    it is only added for fastroute. Cathodes, anodes, +170V and supplies get only F.Cu/B.Cu in the
    DSN. The board is saved in its own place, never via a copy: pcbnew writes `.kicad_pro` from the
    project next to the file that was loaded, and a copy with an old project file gives +170V back
    the default class. The net classes are therefore written again at the end.
  * `hardware/tools/rute_fb.py` routes one net between two pads with A* on F.Cu/B.Cu (HV clearance by
    default). It is used for nets that end up on inner layers. With `CL_LV`, low-voltage nets get full
    HV clearance only to HV nets and smaller clearance to everything else.
  * `bash hardware/tools/drc.sh` fills the pours and runs DRC with schematic parity. It also checks
    that no HV, supply or cathode traces are on In1.Cu/In2.Cu.
  `hardware/tools/blokker.py` draws labelled boxes around the function blocks in the silkscreen,
  `hardware/tools/silk.py` places the references, and the images are made by `hardware/tools/render.sh`.
* Net classes:
  * **HV** (+170V, ANODE*, HV_SW and the divider nodes: HV_FB1–3 and HV_MAAL1–2) has **0.8 mm**
    clearance. The nodes have their own labels in the schematic, so the patterns do not depend on
    automatic net names.
  * **Power** (VBUS, VBUS_IN, +3V3, +5V, SW_3V3 and HV_ISENSE) has 0.4 mm traces and 0.6 mm vias.
  * **VBUS, VBUS_IN, HV_SW and HV_ISENSE are as wide as space allows:** HV_SW 1.0 mm, and most of
    VBUS (about 170 of 217 mm), VBUS_IN and HV_ISENSE 0.8 mm. Where the trace must pass a pad or via,
    it narrows for a short stretch (down to 0.2–0.3 mm at J1 and fine-pitch pads), which still
    carries about 0.7–1 A.
  * Note: `kicad-cli sch upgrade` puts "/" in front of all patterns in `.kicad_pro`, so +170V, VBUS
    and the supplies ended up in Default (0.2 mm clearance). `gen_schematic.py` therefore rewrites
    the patterns after the upgrade (`write_netclasses()`). Check the net classes after saving in KiCad.
* **Routing status:** fully routed, **0 DRC errors, 0 unconnected items and 0 silkscreen
  warnings**. The only warning is that J1 differs from the library, and that is only because of its
  own 3D model.
  * 1475 traces and 360 vias. Of about 4660 mm of traces, 2530 mm are on F.Cu, 310 mm on B.Cu,
    1440 mm on In1 and 380 mm on In2. **No HV, Power or cathode traces are on the inner layers.**
  * **The cathodes** are laid by script as straight traces on F.Cu (see TPIC6B595 above), from the
    tube pins to the TPIC6B595s on the component side, and no traces run between the tube pins. The
    anodes run on F.Cu and B.Cu.
  * **GND stitching:** small GND areas with only one connection to the rest have extra vias (at
    least two per area, more on large areas).
  * **Pin 19 (GND) on the TPICs** sits between SER OUT and a cathode trace and gets only one spoke to
    the GND pour. This is allowed in `nixie-clock.kicad_dru`, because pins 10 and 11 are also GND and
    have their own vias.
  * **The placement was done by hand** in KiCad (last 2026-11-15: the board was shortened to 180 mm
    and most parts moved, including J1, U6, U1 and U10–U12; C20 is moved 1.6 mm to the left to make
    room for the cathodes around N4). All routing was removed, the cathodes laid as straight traces by
    script and the rest routed with `rute_mer.py` (fastroute). The traces out of J1 are the same as in
    `usb_prerute`, mirrored to the new placement, and the GND pads got fanout vias (`gnd_fanout`) and
    stitching afterwards. The GND pads on U5 (pads 2 and 5) have no room for a via and connect
    through the GND pour on F.Cu; `nixie-clock.kicad_dru` accepts one thermal spoke there, as for pin
    19 on the TPICs.
  * **References are numbered per block** in the schematic's order (1 USB-C and PD, 2 3.3 V, 3 5 V,
    4 boost, 5 nRF, 6 RTC and VBUS measurement, 7 level shifter, drivers and tubes). Within each block
    the numbers are consecutive. Each tube has an anode resistor and two point resistors in sequence:
    R25–R27 (tube 1), R28–R30 (tube 2), R31–R33 (tube 3) and R34–R36 (tube 4). The 4.7 kΩ part of the
    anode resistor came later and is called R39–R42 (tubes 1–4).
  * The rest is routed by fastroute, with the cathodes, HV and supplies locked to F.Cu and B.Cu. One
    +3V3 connection (to U5) was laid with `rute_fb.py` with `CL_LV=0.25`.
  * The no-GND-pour zones in the tubes are rule areas that only forbid copper pours. KiCad still
    exports them as ordinary keepouts to Freerouting, so `patch_dsn()` removes them from the DSN file.
    Signals (inner layers) should still not run through them. When rerouting signals, temporary rule
    areas with the same outline are therefore added on In1 and In2 only (with a different start node,
    so `patch_dsn()` leaves them alone), and removed again afterwards. This is how the I2C trunk and
    HV_PWM were routed around the tubes on 2026-11-16.
  * Freerouting 2.5 with a per-layer trace cost: In1/In2 cost 1.0, F/B cost 3.0, and vias cost 10.
    The costs are given via a separate `freerouting.json` (`gen_pcb.py` creates it in a temporary
    folder and starts Freerouting with `-Duser.home` there), because Freerouting 2.x discards the
    whole DSN file if it contains `autoroute_settings`.
  * Freerouting skips GND (`--router.autorouter.ignore_net_classes=GND`). The fanout vias and the J1
    traces are fixed in the DSN file and are obstacles for the other nets.
  * In the DSN file, Power is routed 0.3 mm wide, because 0.4 mm does not fit between pads with
    0.5 mm pitch. Each NPTH hole gets a keepout circle, and the board edge gets keepout strips,
    because Freerouting otherwise only keeps 0.2 mm to holes and the edge.
  * **USB at J1, without via-in-pad:** the pads on the GT-USB-7051 are in two rows with 0.79 mm
    pitch. Just outside the rows are the shield pads and the footprint's keepout on B.Cu (F.Cu after
    mirroring), so there are only four narrow "windows" out: above and below the keepout on each
    side. All exits are laid by hand and locked (`usb_prerute` in `gen_pcb.py`), with 0.2 mm traces
    and clearance:
    * D− (A7–B7) runs diagonally between the rows and out from A7, top right.
    * D+ leaves from A6 (bottom right) and from B6 (top left), and Freerouting connects them.
    * VBUS: A9–B4 and A4–B9 are bridged between the rows. A9 leaves top right and B9 to a via
      bottom left.
    * CC1 leaves bottom right and CC2 top left.
    * Each GND pad goes straight to the nearest shield pad, which is plated through.
  * `nixie-clock.kicad_dru`: the GND pads on J1, J2 and C16 accept one thermal spoke
    (`min_resolved_spokes 1`), because they are surrounded by traces and also connected by traces.
    Copper to edge is 0.4 mm in the board setup: JLC requires 0.3 mm, and J1's own pads sit 0.42 mm
    from J1's own NPTH hole.
* **Warning:** `gen_pcb.py place` and `route` create the board from scratch and delete your traces.
  Do not run them after you have started routing by hand. `finish` is safe to run.
* Preferably keep **2.5 mm** between 170 V nets and low voltage where there is room. Mill slots where
  it is tight, and mark the 170 V area with silkscreen (done on both sides).
* The IN-14 footprint (`hardware/nixie.pretty`) has 13 holes (Ø0.9 mm for Ø0.5 mm leads) evenly spaced
  on a Ø11 mm circle. The pin order is checked against
  [tube-tester.com](https://www.tube-tester.com/sites/nixie/data/in-14/in-14.htm). The datasheet shows
  the tube **seen from below**, so the footprint (seen from above) is mirrored: the pins go
  anticlockwise.
* The 3D model of the IN-14 is a simplified illustration. All other parts use KiCad's official STEP
  models, except the RV-3032 (own simple model, because the library lacks it), the E73 module (simple
  box) and the supercapacitor C23 (own flat model; the footprint `CP_Radial_D14.0mm` has a tall
  electrolytic as its 3D model).

### Routing by hand

Checklist in the recommended order:

1. **The boost loop** (L2 – Q1 – D2 – C16/C17 – R5): as short as possible and wide traces, with the
   return straight down into the GND plane. Keep **0.8 mm** clearance on the HV nets, and preferably
   **2.5 mm** to low voltage.
2. **USB D+/D−** from J1 via the USBLC6 to the module: short and as a pair. Full-speed USB (12 Mbit/s)
   tolerates layer changes and a split GND pour.
3. **Power:** VBUS, +3V3, +5V and the input voltage with the Power class (0.4 mm).
4. **The TPIC6B595 outputs** to the cathodes on the tubes (only F.Cu and B.Cu) and **the anodes**
   (HV class).
5. **The rest:** level shifter (HV_SCK/DIN/LE/BL), I2C to the STUSB4500 and RTC, SWD/NRESET,
   PD_ALERT, RTC_INT and VBUS_SENSE.
6. **The antenna:** the E73 module has a u.FL connector for an external antenna. The rule area
   `KEEPOUT_ANTENNE` still keeps the antenna end of the module free of copper (no traces, vias or
   pours on any layer), so a variant with a built-in antenna (E73-2G4M08S1C, same footprint) can be
   used. The zone runs from the board edge (x = 65) to just before the module's pads (x = 69.3), and
   from mounting hole H2 to H4 (y = 57.5–91). It came back on 2026-11-16; the GND vias along the edge
   and the VBUS_SENSE and I2C_SCL traces that ran there have been moved.

When everything is routed:

* `kicad-python tools/gen_pcb.py finish` (in `hardware/`) adds GND pours on all four layers and
  stitching vias. It does not touch your traces, but check DRC afterwards. Run it before `snu`.
* `kicad-python tools/gen_pcb.py snu` mirrors the whole board (see "Mirrored board"). Run it once at
  the end.
* DRC in KiCad should give **0 errors and 0 unconnected items**.
* `kicad-python tools/blokker.py` draws labelled outlines around the function blocks (USB-C PD,
  USB-C, 3,3 V, 5 V, BOOST 170 V with the trim circuit, nRF52840, SWD, RTC and NIVÅSKIFTER). The
  outline follows the parts: courtyard, pads and silkscreen (+ 0.3 mm) are merged on a 0.25 mm grid,
  gaps under 4 mm are filled (10 mm for the boost, which sits around tube 2), and other parts are cut
  away. Run `silk.py` afterwards.
* `kicad-python tools/silk.py` places the references in the silkscreen. A reference must be at least
  0.3 mm closer to its own component than to any other, so it is clear which one it belongs to. They
  are placed as close to the component as possible, but never over other silkscreen, exposed copper,
  holes, other components or closer than 0.5 mm to the board edge. If a reference does not fit at
  1.0 mm, 0.8 mm is tried. Texts on the board, such as the title, are only moved if they collide.
* `kicad-python tools/logo.py` puts the tårnseiler logo (`hardware/logo/tarnseiler.svg`) in the
  silkscreen on both sides (`LOGO` in the script): 8 mm above the title on the component side and
  9 mm between tubes 2 and 3 on the tube side, mirrored there so it reads correctly. The SVG is
  converted to filled polygons, not a raster image, so JLCPCB gets sharp vectors in the Gerber files.
  The ring is 0.3 mm wide at 8 mm, well above the 0.15 mm minimum. The same logo is in the schematic,
  next to the title block. Run `silk.py` afterwards.
* Run `tools/render.sh` for new images, and update the status in the README.
* Before ordering: verify the component values marked "verify"/"candidate".

## Ordering from JLCPCB

`python3 hardware/tools/jlc.py` creates everything in `hardware/production/`:

* `nixie-clock-gerber.zip`: copper layers, mask, paste, silkscreen, outline and drill files (PTH and
  NPTH separately).
* `nixie-clock-bom-jlc.csv` and `nixie-clock-cpl-jlc.csv` for SMD assembly on the top.
  * **In the BOM and CPL:** all SMD parts and J1 (USB-C).
  * **Left out:** the parts soldered by hand (J2, J3, J4, J5, C16 and C23), the tubes and the mounting holes.
  * The "LCSC" column is filled in for all lines from `LCSC` in `jlc.py`. All ordinary capacitors and
    resistors are **basic parts** (32 of 45 lines, no extra fee), including the HV divider, the
    measurement divider, the anode resistors and R5. The only extended passive part is C17 (100 nF
    250 V). 13 different extended parts in total, the others are ICs, the TVS diode, L2, Q1, the fuse
    and the USB connector.
  * The boost input has C11 and C34 (2 × 10 µF 50 V 1206, the same part as C1/C5).
  * The capacitor values are the ones JLCPCB matches (e.g. "10u 50V"), so the comment matches the part.

Options on the order page:

* **The board:**
  * 4 layers, 180 × 48.6 mm, 1.6 mm thick.
  * Stackup **JLC04161H-7628**, which matches the stackup in the board file.
  * Solder mask **black**, silkscreen **white** and surface finish **ENIG**.
  * Outer copper 1 oz, inner 0.5 oz.
  * Minimums: trace 0.125 mm, via 0.5/0.3 mm and 0.4 mm from copper to edge. All standard.
* **Order number:** choose "Remove order number" or "Specify a location", otherwise they print it in
  the silkscreen.
* **Assembly (PCBA):** top side only (all SMD parts are on F). Upload the BOM and CPL.
  * Check the **rotation** in the preview, especially on the ICs, Q1 and J1. KiCad and JLCPCB do not
    always use the same zero orientation.
  * The nRF module (E73) and the RTC (RV-3032) were chosen because JLCPCB has them in stock. If they
    are unavailable, they can be sourced via "Global Sourcing", or sent in yourself.
* **J1:** JLCPCB mounts the connector. If the shield pins are not soldered well enough, solder them
  from the tube side.

## Enclosure and mounting

The clock is mounted in a wooden box with 15 mm walls and a 3 mm aluminium plate on top. The tubes
stick up through holes in the plate, and there is about 50 mm of air from the board down to the
bottom. How the box was built is described in [enclosure.md](enclosure.md).

```
   alu 3 mm  ═══════╤══○══○══○══○══╤═══════   ← holes approx. Ø19 mm for the tubes
                    │   standoff   │            (M3, metal → GND)
   board     ───────┴──────────────┴───────   ← mounted upside down: tubes up, all parts down
                         ┌┴┐ J1 (vertical USB-C)
                         │ │  short extension cable
   wood 15 mm ║        ──┘ └────────────► ╟[USB-C panel connector]  ← back wall
```

* **USB-C:** J1 sits on the component side and points down. A short extension cable (USB-C male →
  USB-C female with a screw flange) goes to a **panel connector in the back wall**. The cable must
  carry **CC and USB 2.0 data** and handle PD (≥ 3 A / 60 W). Power-only cables work for neither the
  12 V negotiation nor programming. Panel connectors are made for 2–3 mm panels, so mill a pocket
  from the inside until about 3 mm of wood remains, or fit a small piece of aluminium.
* **Grounding:** All four mounting holes are plated and connected to GND (H1–H4). Use metal
  standoffs, and the aluminium plate is grounded.
* **Distance to the aluminium plate:** Only the tubes are on the top side, so the standoffs are chosen
  by how high the tubes should stick up. The tube pins (170 V) are soldered on the component side,
  but the holes are open towards the aluminium, so keep at least a few millimetres of air and
  preferably put an insulating sheet (polycarbonate or Kapton) under the aluminium. The tallest parts
  on the component side are C16 and L2 (7.8 mm), which hang down into the air space in the box.
* **Bluetooth:** the nRF module sits on the component side at the right end of the board, with the
  aluminium plate above the board. It has a u.FL connector for an external antenna, so put the
  antenna **outside the metal**: an SMA connector through the wooden wall with a small rod antenna, or
  a flex antenna glued to the inside of a wooden wall. The u.FL connector and cable stick about
  3–4 mm down from the module, into the air space under the board.
* **Dimensions:** The board is 180 × 48.5 mm, and the inner cavity must be at least about
  184 × 53 mm (about 214 × 83 mm outside with 15 mm walls).
