#!/usr/bin/env python3
"""Initial footprint import + placement for the front board (reuses the main-board placer).

LEDs line up with the terminals of the main board (seen from the front): DI LEDs along the top edge
under their input terminal pairs, DO LEDs along the bottom edge under their output terminals, the
status LEDs under the power/RS-485 guard. The link header is on the bottom side, over J801.
One-shot bootstrap like place_main.py. Usage: /usr/bin/python3 tools/pcbgen/place_front.py
"""
import os, sys

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kiproj  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import place_main as pm  # noqa: E402

HW = os.path.join(pm.REPO, "hardware", "front-board")
pm.SCH = os.path.join(HW, "office-io-front.kicad_sch")
pm.PCB = os.path.join(HW, "office-io-front.kicad_pcb")
pm.W, pm.H, pm.KEEPOUT = 207.0, 41.8, []
DX = -0.5                       # 207 mm front board centred over the 208 mm main board
DY = -(86.5 - 41.8) / 2         # 41.8 mm front board centred over the 86.5 mm main board
ALL = (0.5, 0.5, pm.W - 0.5, pm.H - 0.5)
LED_Y_TOP, LED_Y_BOT = 3.5, pm.H - 3.5


def main():
    board, comps, pins, pl = pm.build()
    net_refs = {}
    for (r, p), n in pins.items():
        net_refs.setdefault(n.rsplit("/", 1)[-1], set()).add(r)

    def led(name, x, y, r_dy):
        d = [r for r in net_refs[f"LED_{name}_A"] if r.startswith("D")][0]
        res = [r for r in net_refs[f"LED_{name}_A"] if r.startswith("R")][0]
        pl.place(d, x, y, 0)
        pl.place(res, x, y + r_dy, 0)

    for n in range(1, 17):                                  # DI LEDs under the input terminal pairs
        k, j = (n - 1) // 4, (n - 1) % 4
        led(f"DI{n}", pm.hole(k, 2 * j) + 2.54 + DX, LED_Y_TOP, 3.0)
    for m in range(1, 17):                                  # DO LEDs under the output terminals
        led(f"DO{m}", pm.hole(1 + (m - 1) // 8, (m - 1) % 8) + DX, LED_Y_BOT, -3.0)
    for i, name in enumerate(("PWR", "RUN", "ERR", "COMM", "LINK")):   # status under guard 1
        led(name, pm.hole(0, i) + DX, LED_Y_BOT, -3.0)

    # link header on the bottom side, over the main board's J801 (keyed 1:1 ribbon, so only xy matters)
    j801 = (116.11 + DX, 48.66 + DY)
    link = [r for r in comps if comps[r]["value"] == "MAIN LINK"][0]
    pl.place(link, j801[0], j801[1], 90)
    fp = pl.fps[link]
    fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
    pl.rects[-1] = pl.bbox(fp) if fp.GetCourtyard(pcbnew.B_CrtYd).BBox().GetWidth() == 0 else (
        lambda bb: (pcbnew.ToMM(bb.GetX()) - pm.OX, pcbnew.ToMM(bb.GetY()) - pm.OY,
                    pcbnew.ToMM(bb.GetRight()) - pm.OX, pcbnew.ToMM(bb.GetBottom()) - pm.OY))(
        fp.GetCourtyard(pcbnew.B_CrtYd).BBox())

    # USB-C at the right end (front-cover cutout), buttons next to it
    usb = [r for r in comps if comps[r]["value"] == "USB-C"][0]
    pl.place(usb, 197.0, pm.H / 2, 90)
    for name, y in (("RESET", 14.0), ("BOOT", 27.8)):
        sw = [r for r in comps if comps[r]["value"] == name][0]
        assert pl.near(sw, 184.0, y, ALL), sw

    # shift registers next to their LED groups, then everything else by connectivity
    order = sorted(r for r in comps if r.startswith("U"))
    rest = [r for r in sorted(comps) if r not in pl.placed]
    decoupled = set()
    for r in order + [r for r in rest if r not in order]:
        if r in pl.placed:
            continue
        # ignore bus nets (SPI clock/latch/OE reach every chip) so each '595 sits by its own LEDs
        sig = {n for (q, p), n in pins.items() if q == r and n.rsplit("/", 1)[-1] not in pm.POWER
               and (len(net_refs[n.rsplit("/", 1)[-1]]) <= 3 or not r.startswith("U"))}
        pts = [(x, y) for q in pl.placed if q != r for (_, n, x, y) in pl.pads(q) if n in sig]
        if not pts:                                         # decoupler: next to the nearest unpaired IC
            ics = [q for q in order if q in pl.placed and q not in decoupled
                   and comps[q]["sheet"] == comps[r]["sheet"]]
            q = ics[0] if ics else None
            decoupled.add(q)
            pts = [(pcbnew.ToMM(pl.fps[q].GetPosition().x) - pm.OX + 5, pcbnew.ToMM(pl.fps[q].GetPosition().y) - pm.OY)] \
                if q else [(pm.W / 2, pm.H / 2)]
        tx, ty = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        tx, ty = min(max(tx, 3), pm.W - 3), min(max(ty, 9), pm.H - 9)    # keep the LED rows clear
        if not pl.near(r, tx, ty, (0.5, 7.5, pm.W - 0.5, pm.H - 7.5)):
            raise SystemExit(f"no room for {r}")
    kiproj.save(board, pm.PCB)
    print(f"placed {len(pl.placed)} footprints, {board.GetNetCount()} nets")


if __name__ == "__main__":
    main()
