#!/usr/bin/env python3
"""Copy all schematic symbol fields (Voltage, Tolerance, LCSC, MPN, ...) onto the PCB footprints, hidden.
Same effect as the field part of KiCad's "Update PCB from Schematic"; safe to re-run.
Usage: /usr/bin/python3 tools/pcbgen/sync_fields.py main|front
"""
import os, sys

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kiproj  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import place_main as pm  # noqa: E402

B = {"main": "hardware/main-board/office-io-main", "front": "hardware/front-board/office-io-front"}[sys.argv[1]]
pm.SCH, pm.PCB = os.path.join(pm.REPO, B + ".kicad_sch"), os.path.join(pm.REPO, B + ".kicad_pcb")
comps, _ = pm.netlist()
board = pcbnew.LoadBoard(pm.PCB)
SKIP = {"Reference", "Value", "Footprint"}
n = 0
for fp in board.GetFootprints():
    c = comps.get(fp.GetReference())
    if not c:
        continue
    for k, v in c["fields"].items():
        if k in SKIP:
            continue
        f = fp.GetField(k) if fp.HasField(k) else None
        if f is None:
            f = pcbnew.PCB_FIELD(fp, pcbnew.FIELD_T_USER, k)
            f.SetVisible(False)
            f.SetLayer(pcbnew.F_Fab)
            fp.Add(f)
        if f.GetText() != v:
            f.SetText(v)
            n += 1
kiproj.save(board, pm.PCB)
print(f"{n} fields updated")
