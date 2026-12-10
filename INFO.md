# Nixie clock: summary of design choices

1. Four IN-14 tubes, each with the digits 0–9 and two decimal points.
2. Driver: 6 × [TPIC6B595](https://www.ti.com/lit/ds/symlink/tpic6b595.pdf) (8 channels each, 50 V open drain) on SPI, static drive without multiplexing, the same approach as EEVblog's "uNixie". [HV5622](https://www.microchip.com/en-us/product/HV5622) (220 V) was the first choice, but it is not in stock at JLCPCB. An unlit cathode floats up to the TPIC's built-in clamp at about 50 V, so anode–cathode is about 120 V, below the striking voltage. The chips sit on the component side together with the rest of the SMD parts.
   - TPIC6B595 has **5 V logic** (VIH ≥ 0.85 × VCC). It is powered from a 5 V LDO, and CLK, DIN, LE and BL are level-shifted with a [CD40109B](https://www.ti.com/lit/ds/symlink/cd40109b.pdf). Data is clocked on the rising edge (SPI mode 0), and G (BL) is active low.
3. Power: USB-C PD, **at least 12 V in** (12, 15 or 20 V). The 170 V boost is sized for 12–20 V in. High voltage is only switched on when VBUS has been ≥ 11.2 V for 1 s, and switched off below 10.8 V.
4. PD chip: **[STUSB4500](https://www.st.com/resource/en/datasheet/stusb4500.pdf)** (ST), replacing the [CH224Q](https://www.wch-ic.com/products/CH224.html). Firmware sets the sink PDOs to 20 V (PDO3, highest priority) and 15 V (PDO2) and sends a soft reset, because a higher input makes the boost's job easier. The charger's profiles are read via ALERT. If both 20 and 15 V are missing, firmware changes PDO3 to 12 V. If the charger does not offer ≥ 12 V, HV stays off and the web page shows a warning.
5. High voltage: boost to about 170 V, a MOSFET rated 300 V or more, controlled by HV_EN from the MCU.
6. MCU: [nRF52840](https://docs.nordicsemi.com/bundle/ps_nrf52840/page/keyfeatures_html5.html) module, firmware in Rust (Embassy + TrouBLE + nrf-sdc).
7. Radio: BLE for now. The chip also has 802.15.4, so Zigbee/Thread may come later (there is no mature Zigbee stack in Rust yet). [ESP32-C6](https://www.espressif.com/sites/default/files/documentation/esp32-c6_datasheet_en.pdf) (WiFi + BLE + Zigbee, NTP) was considered and rejected.
8. Time: [RV-3032](https://www.microcrystal.com/fileadmin/Media/Products/RTC/Datasheet/RV-3032-C7.pdf) RTC (±2.5 ppm) with a backup capacitor and trickle charging. Settings are stored in the RTC's EEPROM.
   - **macOS and Android**: The web page (Web Bluetooth) writes the time to the clock's Current Time characteristic (CTS 0x2A2B) automatically on connect.
   - **iPhone**: The clock is meant to read the phone's Current Time Service as a GATT client (not implemented yet).
   - The web page shows the **input voltage**: measured VBUS, negotiated PD voltage and maximum current, which voltages the charger offers, and whether HV is on. It also controls brightness, night mode, 12/24 h and anti-cathode-poisoning.
9. PCB: KiCad, black solder mask.
