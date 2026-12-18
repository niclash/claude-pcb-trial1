# Mechanical: Camdenboss CNMB/12/2

Sources (download again if needed; not stored here):
- General assembly drawing: https://camdenboss.com/products/drawing/CNMB_12_2.PDF (DWG: `.../CNMB_12_2.DWG`)
- Terminal guard, 5.08 mm perforated: https://camdenboss.com/products/drawing/CNMB_3_TG508P.PDF
- Terminal guard, RJ45: https://camdenboss.com/products/drawing/CNMB_3_TGRJ45.PDF
- Camdenboss does not publish a STEP model for CNMB/12/2. Model it in KiCad from the numbers below, or ask Camdenboss for one.

## Enclosure (drawing CNMB-12-2)
| Item | Value |
|---|---|
| Overall L × H × D | 212.1 × 90 × 58 mm (H is the dimension across the DIN rail, which must fit the 100 mm gap) |
| PCB A (main, base) | 86.5 × 208 mm, on 5 mm pillars. Top of the PCB sits about 10.1 mm from the base rear |
| PCB A mounting | 2× Ø3 diagonal, 191 mm (along the length) × 50 mm (across), symmetric about the PCB centre. In KiCad these are H1/H2 |
| PCB C (front) | 41.8 × 207 mm, slides into 1.9 mm slots on its long edges. About 47.1 mm from the base rear, so about 9 mm of clearance under the cover |
| Clearance on PCB A under the terminal tiers | about 15 mm (estimated from section A-A; confirm from the DWG) |

## Terminal guards
| Guard | Positions | Pitch | First hole from guard edge | Guard length |
|---|---|---|---|---|
| CNMB/3/TG508P | 9 | 5.08 mm | 6.1 mm | 52.8 mm |
| CNMB/3/TGRJ45 | 5 + RJ45 opening (17.5 mm) | 5.08 mm | about 6.0 mm | 52.6 mm |

Screw hole centre: 5.81 mm from the outer edge of the guard (TG508P). Each terminal's screw axis must line up with this.

## Terminal allocation
- **Top edge** (4 × TG508P = 36 positions): J501–J504, one 8-pole block per guard (IN_n / 24V_SWg pairs). The 9th position of each guard is empty.
- **Bottom edge** (3 × TG508P + TGRJ45):
  - Guard 1: J101 (+24V, +24V, 0V, 0V, FE) and J701 (RS-485 A, B, 0V, SHLD).
  - Guard 2: J601 (OUT1–8, 0V).
  - Guard 3: J602 (OUT9–16, 0V).
  - Guard 4: the RJ45. Its 5 screw positions are unused.

## To do before PCB placement
1. Build a simple KiCad 3D model (box plus the guard hole grid) or a Cmts.User overlay from the DWG. Then place the terminal footprints on the exact guard grid.
2. Check the KF128-5.08 terminal height and screw position against the guard (5 mm guard top, 14.8 mm skirt).
