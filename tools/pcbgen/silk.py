#!/usr/bin/env python3
"""Tidy silkscreen reference designators: 0.8 mm text, moved to the first free spot around the part
(above, below, right, left) that clears pads, silk graphics, other designators and the board edge.
Designators that fit nowhere are hidden (the F.Fab assembly drawing still shows every reference).
Safe to re-run. Usage: /usr/bin/python3 tools/pcbgen/silk.py main|front
"""
import os, sys

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kiproj  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PCB = os.path.join(REPO, {"main": "hardware/main-board/office-io-main.kicad_pcb",
                          "front": "hardware/front-board/office-io-front.kicad_pcb"}[sys.argv[1]])
MM = pcbnew.FromMM
SIZE, THICK, GAP = MM(0.8), MM(0.12), MM(0.2)


def box(bb, m=0):
    return (bb.GetLeft() - m, bb.GetTop() - m, bb.GetRight() + m, bb.GetBottom() + m)


def hit(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


board = pcbnew.LoadBoard(PCB)
edge = box(board.GetBoardEdgesBoundingBox(), -MM(0.3))
obst = {pcbnew.F_SilkS: [], pcbnew.B_SilkS: []}
for fp in board.GetFootprints():
    for pad in fp.Pads():
        for side in obst:
            obst[side].append(box(pad.GetBoundingBox(), GAP))
    for g in fp.GraphicalItems():
        if g.GetLayer() in obst and g.GetClass() != "PCB_TEXT":
            obst[g.GetLayer()].append(box(g.GetBoundingBox(), MM(0.1)))
for t in board.GetTracks():
    if t.GetClass() == "PCB_VIA":
        for side in obst:
            obst[side].append(box(t.GetBoundingBox(), MM(0.1)))

moved = hidden = 0
for fp in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
    ref = fp.Reference()
    if ref.GetLayer() not in obst or fp.GetReference().startswith("H"):
        continue
    side = ref.GetLayer()
    ref.SetTextSize(pcbnew.VECTOR2I(SIZE, SIZE))
    ref.SetTextThickness(THICK)
    ref.SetVisible(True)
    cy = box(fp.GetCourtyard(pcbnew.F_CrtYd if side == pcbnew.F_SilkS else pcbnew.B_CrtYd).BBox())
    if cy[2] - cy[0] <= 0:
        cy = box(fp.GetBoundingBox(False))
    cx, cyc = (cy[0] + cy[2]) // 2, (cy[1] + cy[3]) // 2
    h = SIZE // 2 + MM(0.15)
    cands = [((cx, cy[1] - h), 0), ((cx, cy[3] + h), 0), ((cy[2] + h, cyc), 90), ((cy[0] - h, cyc), 90),
             ((cx, cyc), 0)]
    for k, ((x, y), ang) in enumerate(cands):
        ref.SetTextAngleDegrees(ang)
        ref.SetPosition(pcbnew.VECTOR2I(int(x), int(y)))
        b = box(ref.GetBoundingBox())
        # butt the real text box against the courtyard side (text boxes are taller than the glyphs)
        d = MM(0.05)
        shift = [(0, cy[1] - d - b[3]), (0, cy[3] + d - b[1]), (cy[2] + d - b[0], 0), (cy[0] - d - b[2], 0),
                 (0, 0)][k]
        ref.SetPosition(pcbnew.VECTOR2I(int(x + shift[0]), int(y + shift[1])))
        b = box(ref.GetBoundingBox())
        if b[0] < edge[0] or b[1] < edge[1] or b[2] > edge[2] or b[3] > edge[3]:
            continue
        if not any(hit(b, o) for o in obst[side]):
            obst[side].append(box(ref.GetBoundingBox(), MM(0.1)))
            moved += 1
            break
    else:
        ref.SetVisible(False)
        hidden += 1
kiproj.save(board, PCB)
print(f"designators placed: {moved}, hidden (no room): {hidden}")
