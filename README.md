# Office IO Controller

DIN-rail controller for the new office (in-house, one-off): STM32H563 + 10/100 Ethernet, RS-485 Modbus, USB,
16 MB W25Q128 log flash, 16 digital inputs (door/window/shelf micro-switches), 16 × 24 V outputs driving
external 230 VAC coupling relays, 24 VDC supply, fixed 5.08 mm screw terminals.
Enclosure: Camdenboss CNMB/12 (90 mm high).

- `hardware/main-board/office-io-main.kicad_pro`: main board, 86.5 × 208 mm, 4 layers
- `hardware/front-board/office-io-front.kicad_pro`: LED/USB front board, 41.8 × 207 mm, 2 layers
- `docs/PLAN.md`: requirements, architecture, terminal allocation, phases
- `docs/bom-main.csv`, `docs/bom-front.csv`: BOMs exported from the schematics (`tools/check_all.sh`)
- `tools/schgen/`: one-shot schematic generators (do not rerun after hand edits)
- `tools/pcbgen/`: board pipeline. `build_main.sh [--route]` rebuilds the main board from the scaffold:
  place → pre-route → fanout → Freerouting → fields → silk. **It discards manual layout work.**
- `tools/check_all.sh`: pinout, ribbon link, ERC and BOM checks. `tools/export_jlc.sh`: DRC-gated JLCPCB gerbers, drill, BOM and CPL
- `firmware/pinout.csv` + `tools/check_pinout.py`: validated MCU pin assignment
- `mechanical/README.md`: enclosure and terminal-guard dimensions
