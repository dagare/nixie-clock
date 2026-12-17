"""Part placement of the 2017 board, measured from photos of the bare boards.

Coordinates are mm in the photo frame seen from the FRONT (tube side): x along the board from
the NX1 end, y down from the driver edge; the board is 185 × 55.4 mm. Measured from photos
(about ±0.3 mm), then corrected against flatbed scans of both sides (images/scan-*.jpg).
Front parts give the footprint position and rotation as on the front.
Back parts give the front-view position of the footprint origin (pad 1 for through-hole parts)
and the rotation as seen from the BACK; place.py flips them onto B.Cu.
"""
W, H = 185.0, 55.4

LIB = "old2017"
SOIC20 = "Package_SO:SOIC-20W_7.5x12.8mm_P1.27mm"
SOIC14 = "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm"
RV = "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P2.54mm_Vertical"
CP4 = "Capacitor_THT:CP_Radial_D4.0mm_P2.00mm"
CP63 = "Capacitor_THT:CP_Radial_D6.3mm_P2.50mm"

# ref: (footprint, value, x, y, rot, side)
# Vertical resistors: pad 1 is the pad with the body circle; rot 90 = pad 2 above (-y), 0 = pad 2 to +x.
PARTS = {
    # --- front: drivers, tubes, the small vertical resistors --------------------------------
    "U5": (SOIC20, "TPIC6B595", 22.51, 8.54, 0, "F"),
    "U6": (SOIC20, "TPIC6B595", 49.05, 8.51, 0, "F"),
    "U7": (SOIC20, "TPIC6B595", 71.29, 8.435, 0, "F"),
    "U9": (SOIC20, "TPIC6B595", 91.77, 8.455, 0, "F"),
    "U8": (SOIC20, "TPIC6B595", 112.86, 8.38, 0, "F"),
    "U10": (SOIC20, "TPIC6B595", 170.86, 8.21, 0, "F"),
    "U12": (SOIC20, "TPIC6B595", 169.55, 46.04, 90, "F"),
    "U13": (SOIC14, "74HCT04", 142.42, 28.06, 0, "F"),
    "NX1": (f"{LIB}:IN-14", "IN-14", 22.55, 27.70, 0, "F"),
    "NX2": (f"{LIB}:IN-14", "IN-14", 71.72, 27.66, 0, "F"),
    "NX3": (f"{LIB}:IN-14", "IN-14", 118.42, 27.54, 0, "F"),
    "NX4": (f"{LIB}:IN-14", "IN-14", 165.02, 27.44, 0, "F"),
    "R1": (RV, "100k", 29.65, 18.60, 90, "F"),
    "R2": (RV, "100k", 14.43, 18.47, 90, "F"),
    "R3": (RV, "100k", 79.45, 19.47, 90, "F"),
    "R4": (RV, "100k", 64.17, 19.39, 90, "F"),
    "R5": (RV, "100k", 122.00, 16.20, 90, "F"),
    "R6": (RV, "100k", 109.79, 18.25, 180, "F"),
    "R7": (RV, "100k", 172.56, 18.28, 0, "F"),
    "R8": (RV, "100k", 162.43, 15.27, 90, "F"),
    "R9": (RV, "22k", 42.74, 18.45, 180, "F"),
    "R10": (RV, "22k", 45.70, 18.50, 0, "F"),
    "R11": (RV, "22k", 93.05, 21.93, 0, "F"),
    "R25": (RV, "10k", 86.93, 21.95, 0, "F"),
    "R12": (RV, "22k", 176.65, 32.97, 90, "F"),
    "R19": (RV, "10k", 180.18, 44.62, 270, "F"),
    "R21": (RV, "10k", 9.38, 6.27, 90, "F"),
    "R22": (RV, "10k", 32.76, 2.95, 0, "F"),
    "R23": (RV, "10k", 57.88, 1.30, 270, "F"),
    "R24": (RV, "10k", 99.70, 1.25, 270, "F"),
    "R26": (RV, "10k", 157.45, 5.52, 90, "F"),
    # --- back: NodeMCU, modules, 5 V and 170 V supplies -------------------------------------
    "U1": (f"{LIB}:NodeMCU_v2", "NodeMCU", 153.27, 12.45, 0, "B"),
    "U2": ("Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical", "DS3231 module (ZS-042)", 122.89, 45.83, 90, "B"),
    "U3": ("Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical", "Buttons (MIN, HOUR)", 102.92, 44.85, 90, "B"),
    "U4": ("Package_TO_SOT_THT:TO-220-3_Vertical", "7805", 5.88, 17.04, 270, "B"),
    "U11": ("Package_DIP:DIP-8_W7.62mm", "MC34063", 24.39, 43.06, 0, "B"),
    "Q1": ("Package_DIP:DIP-4_W7.62mm", "IRFD220", 49.48, 49.54, 180, "B"),
    "Q2": ("Package_TO_SOT_THT:TO-92_Inline", "MPSA55", 43.67, 49.07, 90, "B"),
    "D1": ("Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal", "MUR160", 64.00, 42.83, 0, "B"),
    "D2": ("Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal", "1N914", 38.51, 47.97, 0, "B"),
    "L1": (f"{LIB}:L_SMD_2x5x14_P9mm", "220u", 47.00, 33.10, 180, "B"),
    "C1": ("Capacitor_THT:CP_Radial_D8.0mm_P3.50mm", "C1", 30.25, 39.40, 270, "B"),
    "C2": ("Capacitor_THT:C_Disc_D4.7mm_W2.5mm_P5.00mm", "C2", 28.45, 53.30, 180, "B"),
    "C3": ("Capacitor_THT:C_Disc_D4.7mm_W2.5mm_P5.00mm", "C3", 61.90, 48.10, 270, "B"),
    "C4": (CP63, "220u 35V", 83.35, 41.20, 270, "B"),
    "C15": (CP63, "C15", 83.20, 36.10, 90, "B"),
    "C5": (CP4, "C5", 14.55, 3.25, 0, "B"),
    "C6": (CP4, "C6", 41.05, 3.60, 0, "B"),
    "C7": (CP4, "C7", 62.90, 3.15, 0, "B"),
    "C9": (CP4, "C9", 83.60, 3.50, 0, "B"),
    "C8": (CP4, "C8", 104.55, 3.15, 0, "B"),
    "C13": (CP4, "C13", 125.95, 4.85, 90, "B"),
    "C10": (CP4, "C10", 162.70, 3.45, 0, "B"),
    "C12": (CP4, "C12", 6.35, 10.40, 0, "B"),
    "C11": (CP4, "C11", 6.00, 33.35, 0, "B"),
    "C16": (CP4, "C16", 125.10, 38.30, 180, "B"),
    "C14": (CP4, "C14", 159.75, 50.80, 270, "B"),
    "C17": (CP4, "C17", 99.50, 39.35, 0, "B"),
    "RV1": ("Potentiometer_THT:Potentiometer_Bourns_3296W_Vertical", "20k", 77.75, 46.40, 90, "B"),
    "R13": (RV, "1R2", 11.30, 44.90, 180, "B"),
    "R14": (RV, "1R2", 11.36, 41.95, 180, "B"),
    "R15": (RV, "1k", 40.67, 53.18, 0, "B"),
    "R16": (RV, "473k", 67.12, 41.88, 270, "B"),
    "R17": (RV, "13.7k", 67.17, 48.23, 270, "B"),
    "R18": (RV, "4k", 71.17, 44.46, 270, "B"),
    "CON1": ("Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical", "CON1", 3.20, 44.00, 180, "B"),
}

HOLES = [(3.74, 3.33), (180.20, 3.33), (3.74, 51.70), (180.20, 51.70), (95.60, 27.40)]
