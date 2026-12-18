# Office IO Controller – Development Plan

Status: **Rev 0.7 – both boards routed, DRC clean, JLCPCB files generated; next: review and order**  ·  Tooling: KiCad 10.0  ·  Date: 2026-12-19
Scope: in-house, one-off, internal network only. Not a CE-marked product.

Companion files:
- `docs/bom-main.csv`, `docs/bom-front.csv`: BOMs exported from the schematics
- `docs/bom-v0.csv`: the component-selection record, with alternatives and a stock snapshot
- `firmware/pinout.csv`: MCU pin assignment, checked by `tools/check_pinout.py`
- `mechanical/README.md`: enclosure and terminal-guard dimensions

## 1. Requirements

| # | Requirement | Resolution |
|---|-------------|------------|
| R1 | STM32H563 | **STM32H563VGT6** (LQFP-100, 1 MB flash, 640 KB RAM). The VIT6 (2 MB) is not stocked at JLCPCB. The pinout is identical, so it can be swapped later |
| R2 | Ethernet | 10/100 over RMII to a LAN8742A PHY, RJ45 with built-in magnetics |
| R3 | W25Q128 data logging | W25Q128JVSIQ on OCTOSPI1, quad mode |
| R4 | 16 DI for micro-switches | Door, window and shelf-box switches on 5–10 m cables. 24 V sourcing, a 2-wire cable per switch |
| R5 | 16 DO driving 230 VAC relays | **24 VDC high-side outputs to external DIN coupling relays, coil < 50 mA.** No mains voltage on the PCB |
| R6 | Fixed screw terminals | Fixed, 5.08 mm pitch, aligned to the enclosure's terminal guards |
| R7 | 24 VDC supply | Screw terminals. PSU ≥ 1.5 A |
| R8 | DIN rail, ≤ 100 mm vertical | **Camdenboss CNMB/12/2**, 90 mm high |
| R9 | Extras | Status LED per channel, USB service port, RS-485 Modbus RTU slave. No PoE |
| R10 | Time | NTP only, always on. No RTC battery |
| R11 | MAC address | Derived from the STM32 96-bit UID, locally administered |
| R12 | Isolation | None: common 0 V |
| R13 | Assembly | JLCPCB PCBA for SMD parts. THT terminals soldered in-house |

## 2. Enclosure: Camdenboss CNMB/12/2
It is stocked in single quantities at Farnell, RS, Rapid and DigiKey. It is 90 mm high, which leaves 10 mm for the 100 mm gap between ducts. Camdenboss does not publish a STEP model, so all dimensions come from the 2D drawings. They are listed in `mechanical/README.md`.

| Position | PCB size | Use |
|---|---|---|
| A (base) | **86.5 × 208 mm**, 2× M3 holes (191 × 50 mm, diagonal) | **Main board**, with all terminals and the RJ45 |
| C (under the cover) | **41.8 × 207 mm**, in slots | **Front board**: LEDs, USB-C, buttons |

Order list: 1× CNMB/12/2, 1× CNMB/12/PC (clear cover), 7× CNMB/3/TG508P, 1× CNMB/3/TGRJ45.

## 3. Architecture

```
                        ┌──────────── FRONT BOARD (pos. C, 2-layer, 41.8 x 207) ───────────┐
                        │ 36 LEDs via 5x 74HC595 (SPI3) · USB-C (data) + ESD · RESET · BOOT │
                        └───────────────▲──── 2x8 IDC ribbon ─────────────────────────────────┘
┌──────────────────────── MAIN BOARD (pos. A, 4-layer, 86.5 x 208) ─┼─────────────────────────────────────┐
│ 24V ─ fuse ─ rev-pol ─ TVS ─ filter ─┬─ TPS54360B buck 3V3 ── STM32H563VGT6                             │
│                                      ├─ 24V_SW ─ 4x PTC ─ switches ─ 4x TLP291-4 ─ 16 GPIO (EXTI0..15)  │
│                                      └─ 24V_IO ─ 4x TPS274160A ─ OUT1..16 ◄──── 16 GPIO + FAULT        │
│ W25Q128 ─ OCTOSPI1   LAN8742A ─ RMII   SP3485 ─ USART3+DE (Modbus slave)   SWD · debug UART          │
└────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

Changes from rev 0.3 were driven by JLCPCB stock:
- SN65HVS882 (5 in stock) became discrete optocoupler inputs.
- VNI8200XP (1 in stock) became 4× TPS274160A.
- TLC5925 (23 in stock) became 74HC595.
- LMR36015 became TPS54360B.

Switching from SPI to direct GPIO also has a firmware benefit: every DI transition raises its own interrupt, which suits the event log.

### 3.1 Power
- Terminals: +24V ×2, 0V ×2, FE.
- 2 A PTC (or a 5×20 fuse), reverse-polarity protection (P-FET, part to be chosen), SMBJ33CA TVS, common-mode choke and bulk capacitor.
- **TPS54360B** buck: 60 V in, 3.3 V out. A sense divider feeds the 24 V rail to an ADC.
- **Budget at 24 V:** DO 0.8 A, DI about 0.05 A, logic about 0.1 A, so about **1.0 A**. Use a PSU of 1.5 A or more.

### 3.2 Digital inputs (16), cables 5–10 m
- Per channel, from the terminal to the MCU:
  - terminal IN_n, then a TVS;
  - a 4.7 kΩ resistor and a BZT52C10 zener, which set the threshold at about 11 V (IEC 61131-2 Type 1/3) and the current at about 2.7 mA;
  - the LED of a TLP291-4 optocoupler, with an anti-parallel diode;
  - the optocoupler output pulled up to 3.3 V, an RC filter, then a GPIO with its own EXTI line.
- Wiring: a terminal pair IN_n + 24V_SW per switch. 24V_SW is fed through **4 PTCs of 50 mA**, one per group of 4 inputs. An ADC reads the voltage of each group after its PTC.

### 3.3 Digital outputs (16)
- **4× TPS274160A** (4-channel, 160 mΩ, 24 V industrial high-side switch). It has an adjustable current limit (set to about 200 mA), thermal shutdown and an internal clamp for the inductive kick when a coil switches off.
- One GPIO per channel. The four FLT outputs are wire-ORed into DO_FAULT, and DIAG_EN is shared.
- Terminals: OUT1–16 plus 4× 0V return.

### 3.4 MCU, memory, timing
- STM32H563VGT6 with a 25 MHz HSE crystal and an LSE 32.768 kHz crystal. The RTC is corrected by NTP. VBAT is tied to VDD.
- W25Q128 on OCTOSPI1 (PB2, PE11, PD11, PD12, PE2, PD13).
- The MAC address comes from the UID.

### 3.5 Communications
- **Ethernet:** LAN8742A with a 25 MHz crystal, supplying REF_CLK to PA1. On the 100-pin package TX_EN must go on PA5, because PB11 is not bonded out.
- **RS-485, Modbus RTU slave:**
  - SP3485EN (a JLCPCB Basic part). THVD1450 is a more robust alternative.
  - USART3 with hardware DE on PB14. Failsafe bias is on the board; **termination is external**.
  - TVS of the SM712 type, part to be chosen.
- **USB FS (device):** USB-C on the front board, data only, with ESD protection.

### 3.6 Front board and debug
- 5× 74HC595 drive 40 outputs: 16 DI LEDs (green), 16 DO LEDs (yellow), RUN, ERR, COMM and LINK. PWR is wired directly.
- The board slides into slots, so keep its long edges component-free for 2.5 mm.
- A 2×8 IDC ribbon carries 3V3, GND, SPI3, USB, NRST and BOOT0. The SWD header (10-pin, 1.27 mm) is on the main board.

## 4. Terminal allocation (5.08 mm, fixed screw)
TG508P guards have **9 positions** each, so a side holds 36. The TGRJ45 guard has 5 positions plus the RJ45 opening.

| Edge | Contents | Used / available |
|---|---|---|
| Top (inputs) | J501–J504: IN_n + 24V_SWg pairs, one guard per group of 4 | **32 / 36** |
| Bottom (power, comms, outputs) | guard 1: J101 +24V ×2, 0V ×2, FE + J701 RS-485 A, B, 0V, SHLD · guard 2: J601 OUT1–8 + 0V · guard 3: J602 OUT9–16 + 0V · guard 4: RJ45 | **27 / 27** + RJ45 |

Terminals: KF128-5.08 2P/3P interlocking (C474952 / C474953). Check the screw position and height against the guard before placement.

## 5. MCU pinout
Defined in `firmware/pinout.csv`. Running `python3 tools/check_pinout.py` validates it against KiCad's STM32H563 pin data (alternate functions, duplicates, EXTI lines).
- **Result: 78 of 80 GPIO used** (the 4 crystal pins included). Free pins: PC13, PD14.
- DI1–16 take EXTI0–15, one line each. As a consequence, DO_FAULT1–4 (one wire-OR per driver chip) are polled.
- The PHY has no interrupt line: in REF_CLK-out mode its nINT pin is the 50 MHz REFCLKO.
- Create the STM32CubeMX `.ioc` from this table when firmware starts. Check the clock tree and peripheral configuration there.

## 6. JLCPCB specifics
- Main board: 4 layers, JLC04161H-7628 stackup, 1.6 mm, ENIG. Front board: 2 layers, 1.6 mm, HASL.
- Every symbol gets an `LCSC` field. The BOM/CPL is exported from KiCad.
- Stock was taken from tscircuit's JLCPCB parts mirror on 2026-12-18. Recheck it on jlcpcb.com before ordering.
- Design rules: 0.15/0.15 mm track/space, 0.3/0.45 mm vias.

## 7. Repository layout
```
hardware/main-board/    KiCad project: power, mcu, ethernet, flash, inputs, outputs, comms, front link/debug
hardware/front-board/   KiCad project: leds, usb_ui
hardware/lib/           shared symbols / footprints / 3D models
firmware/               pinout.csv (→ .ioc), firmware
mechanical/             enclosure and terminal-guard dimensions
production/             JLCPCB outputs (generated into production/out/)
docs/                   this plan, bom-v0.csv
tools/                  check_pinout.py, check_all.sh, export_jlc.sh, schgen/ and pcbgen/ generators
```

## 8. Phases
1. ~~Requirements freeze~~ ✔ 2026-12-18
2. ~~Component selection~~ ✔ 2026-12-18. BOM v0 and the validated pinout are done. A few passive and connector part numbers are marked VERIFY.
   - Firmware can start now on a **NUCLEO-H563ZI** (same MCU family, same LAN8742A).
3. ~~Schematics~~ ✔ 2026-12-18. See section 11.
4. ~~Placement~~ ✔ 2026-12-18. See section 12.
5. ~~Routing~~ ✔ 2026-12-19. See section 13.
6. **Order** ← next: review the layout, close the open items in section 10 and 13, then JLCPCB PCBA with the THT parts hand-soldered.
7. **Bring-up**: 24 V power → SWD → Ethernet ping → flash → DI/DO → RS-485 → USB. Then a soak test.

## 9. Firmware-relevant decisions
- Modbus RTU role: **slave**.
- Logging: every DI/DO transition, about 100–1000 per day. That is ≤ 32 KB/day, so the 16 MB ring buffer holds more than a year and flash wear is negligible.
- DI events come from EXTI interrupts with software debounce. PHY and DO faults are polled.

## 10. Open items
These are the BOM lines without an LCSC number:
- LCSC numbers for the HR911105A, SM712 and the 22 µH inductor.
- Terminals and headers, hand-soldered.

Also to check:
- The crystals' load capacitance: 15 pF / 12 pF assumed.
- The STM32H5 VCAP value (2 × 2.2 µF used).
- The TS-1187A pad fit against the TL3342 footprint.
- KF128 terminal fit in the guards.
- Reverse polarity now uses an SS210 series Schottky (about 0.6 W at 1 A): give it a copper pour.

## 11. Schematics (2026-12-18)
- `hardware/main-board`: 8 sheets, about 300 parts. `hardware/front-board`: 2 sheets, 40 status LEDs on 5× 74HC595, USB-C and buttons.
- The sheets were bootstrapped by `tools/schgen` (Python). Pins are connected with net labels, so there are no wires.
  - **From now on, edit them in KiCad.** Re-running the generators overwrites hand edits.
- Verification, all clean as of the commit:
  - Every intended pin connection is checked against KiCad's own netlist export: 930 on the main board, 289 on the front board.
  - ERC reports 0 errors and 0 warnings on both boards.
  - No single-pin nets, and every footprint exists.
  - The ribbon pin-out is identical on both boards.
- `tools/check_all.sh` runs the pinout check, the link check and ERC on both boards, and exports the BOMs.
- Key values:
  - Buck: RT 240 k (404 kHz), FB 47 k / 15 k (3.307 V), UVLO 560 k / 43 k (16.2 V on, 14.3 V off), compensation 5.6 k + 22 n ∥ 150 p, L 22 µH.
  - Outputs: R_CL 3.9 k, about 510 mA limit per channel.
  - Inputs: switching threshold about 13 V at about 2.7 mA.

## 12. Placement (2026-12-18)
- `tools/pcbgen/place_main.py` and `place_front.py` use the pcbnew API:
  - They import every footprint with its schematic link and pad nets, so KiCad's "Update PCB from Schematic" recognises them.
  - Then they place the parts. Like the schematic generators, they are **one-shot**: re-running them discards manual placement.
- **Main board:**
  - Terminals sit on the CNMB guard grid and the RJ45 in the TGRJ45 segment.
  - Each input channel is a column under its terminal pair. Group 4 is compressed to clear H2.
  - Each output driver sits above its 4 terminals, with its freewheel diode and capacitor beside them.
  - The buck hot loop is placed explicitly. Decoupling capacitors are 2.5–6 mm from their pins.
  - In1 is the GND plane and In2 the +3V3 plane.
- **Front board:**
  - DI LEDs run along the top edge under their input terminal pairs, DO LEDs along the bottom edge under their output terminals.
  - PWR/RUN/ERR/COMM/LINK sit under the power guard.
  - Each 74HC595 sits next to its LED group.
  - The 2×8 link header is on the bottom side, over J801. With keyed box headers and a 1:1 ribbon, only its rough position matters.
- **USB-C:** a vertical GT-USB-7051A (C2843970) at the right end of the front board, 10.5 mm tall. It reaches into a cutout in the front cover.
- DRC: both boards are clean apart from unrouted connections. The silkscreen will be tidied while routing.
- New open items:
  - Cut-outs in the front cover for the USB-C port, plus light windows or a clear cover for the LEDs.
  - RESET and BOOT are only reachable with the cover off. That is acceptable, because SWD is the main programming path.
  - Check the terminal pad-row position (5.7 mm from the edge) against the DWG before ordering.

## 13. Routing (2026-12-19)
- **Main board** is rebuilt from the scaffold by `tools/pcbgen/build_main.sh --route`, about 25 minutes:
  1. `place_main.py`: placement. The MCU is now at x=158 next to the PHY, rotated 90°.
     The PHY is rotated 180° so its MDI pins face the RJ45.
     Explicitly placed: crystals with their load caps, MDI terminations in a row, and the buck hot loop with L101's SW pad next to the IC.
  2. `preroute.py`: critical short nets are drawn on F.Cu before anything else (straight or 45° dogleg, A* fallback):
     buck SW/BOOT/FB/COMP, both crystals, VCAP, PHY clock and bias, MDI, and the DO fault wire-OR.
  3. `fanout.py`: a via (or a stub into the exposed pad) for every GND/+3V3 SMD pad.
  4. `route.py`: Freerouting 2.6.0. The pre-routed nets are exported as fixed and restored after the SES import.
     +3V3 is routed with tracks; the In2 pour is extra copper, not the connection.
  5. `sync_fields.py`, `silk.py`.
- Result:
  - DRC with schematic parity: 0 errors, 0 unconnected. 643 vias, 8.3 m of track.
  - In1 is an unbroken GND plane; signals use F.Cu, B.Cu and In2.

  | Net group | Length | Vias |
  |---|---|---|
  | Buck SW node | 15.6 mm | 0 |
  | HSE / LSE crystal | 7–11 mm | 0 |
  | PHY crystal | 9–17 mm | 0 |
  | REF_CLK (PHY → MCU) | 16 mm | 2 |
  | RMII data/control | 16–29 mm | 0–3 |
  | MDI (PHY → jack) | 16–26 mm | 0 (1 on RXP) |
  | USB D+/D− (MCU → J801) | 38 / 38 mm | 2 / 1 |
- **Front board**: routed earlier with GND pours on both sides. DRC: 0 errors, 0 unconnected.
- Rules:
  - Main board minimum track 0.10 mm. Freerouting necks down to 0.115 mm at two DI8 segments by U201 pin 89. JLCPCB 4-layer minimum is 0.09 mm.
  - Thermal relief: 1 spoke minimum on both boards.
- `tools/export_jlc.sh` writes into `production/out/<board>/`:
  - Gerbers and drill files, zipped.
  - A JLCPCB-format BOM and CPL.
  - `hand-solder.txt`, listing parts without an LCSC number.
  - The export is gated on a DRC run.
  - Current totals: main board 263 parts in 53 BOM lines, front board 92 parts in 47 lines.
- Accepted warnings (silk only):
  - The J101/J701 outlines abut by design.
  - The J50x pin-1 marks sit near the TVS pads.
  - 115 small designators on the main board are hidden for lack of room.
- Open items before ordering:
  - Check the CPL rotations in JLCPCB's placement preview, especially the QFNs, the TQFP and the SOT-23s.
  - J202 (front board) is now about 3 × 8 mm off J801. The keyed 1:1 ribbon absorbs that.
  - LCSC numbers for the HR911105A, SM712 and 22 µH inductor. Until then they are hand-soldered.
  - A visual review of the main-board copper in KiCad, especially the 24 V distribution and the In2 +3V3 pour fragments.
