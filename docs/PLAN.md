# Office IO Controller – Development Plan

Status: **Rev 0.4 – components selected, pinout validated, ready for schematics**  ·  Tooling: KiCad 10.0  ·  Date: 2026-12-18
Scope: in-house, one-off, internal network only. Not a CE-marked product.

Companion files:
- `docs/bom-v0.csv`: BOM with LCSC part numbers and a stock snapshot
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
| Top (inputs) | IN1..16 + 24V_SW ×16 (pairs) | **32 / 36** |
| Bottom (power, comms, outputs) | +24V ×2, 0V ×2, FE · RS-485 A, B, 0V, SHLD · OUT1..16 · 0V ×4 · RJ45 | **29 / 32** + RJ45 |

Terminals: KF128-5.08 2P/3P interlocking (C474952 / C474953). Check the screw position and height against the guard before placement.

## 5. MCU pinout
Defined in `firmware/pinout.csv`. Running `python3 tools/check_pinout.py` validates it against KiCad's STM32H563 pin data (alternate functions, duplicates, EXTI lines).
- **Result: 76 of 80 GPIO used** (the 4 crystal pins included). Free pins: PA3, PC3, PE6, PC13.
- DI1–16 take EXTI0–15, one line each. As a consequence, every other input is polled: PHY_NINT and DO_FAULT.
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
tools/                  check_pinout.py
```

## 8. Phases
1. ~~Requirements freeze~~ ✔ 2026-12-18
2. ~~Component selection~~ ✔ 2026-12-18. BOM v0 and the validated pinout are done. A few passive and connector part numbers are marked VERIFY.
   - Firmware can start now on a **NUCLEO-H563ZI** (same MCU family, same LAN8742A).
3. **Schematics** ← next. Main board in this order: power, MCU, flash, Ethernet, inputs, outputs, comms, front link. Then the front board. ERC, then a review.
4. **Placement**: terminals on the guard grid, then the RJ45, then the zones.
5. **Routing**: RMII and MDI, USB, power, IO. DRC against JLCPCB rules.
6. **Order**: JLCPCB PCBA, with the THT parts hand-soldered.
7. **Bring-up**: 24 V power → SWD → Ethernet ping → flash → DI/DO → RS-485 → USB. Then a soak test.

## 9. Firmware-relevant decisions
- Modbus RTU role: **slave**.
- Logging: every DI/DO transition, about 100–1000 per day. That is ≤ 32 KB/day, so the 16 MB ring buffer holds more than a year and flash wear is negligible.
- DI events come from EXTI interrupts with software debounce. PHY and DO faults are polled.

## 10. Open items (resolved during schematics)
Part numbers still to choose, each marked VERIFY in `bom-v0.csv`:
- RJ45 with magnetics; it must fit the 17.5 mm TGRJ45 opening.
- Reverse-polarity P-FET.
- RS-485 TVS.
- IDC header, SWD header and LEDs.

Also to check: load capacitance of both crystals, and whether the KF128 terminals fit the guards.
