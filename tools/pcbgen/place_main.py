#!/usr/bin/env python3
"""Initial footprint import + placement for the main board (KiCad pcbnew API).

- Loads every footprint from the stock libraries, links it to its schematic symbol (KIID path),
  and assigns pad nets from KiCad's own netlist export.
- Places terminals on the CNMB/12 terminal-guard grid, then the regular input/output channel
  structures, then packs the remaining parts per schematic sheet into their board zones.

One-shot bootstrap: run once, then refine in KiCad (re-running discards manual placement).
Usage: /usr/bin/python3 tools/pcbgen/place_main.py
"""
import os, subprocess, sys, tempfile

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kiproj  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "tools", "schgen"))
import kisch  # noqa: E402

HW = os.path.join(REPO, "hardware", "main-board")
SCH = os.path.join(HW, "office-io-main.kicad_sch")
PCB = os.path.join(HW, "office-io-main.kicad_pcb")
FPDIR = "/usr/share/kicad/footprints"

OX, OY = 50.0, 50.0            # board origin (top-left of the 208 x 86.5 outline)
W, H = 208.0, 86.5
# CNMB/12 terminal guards: 4 per side, ~53.03 mm pitch, PCB 2.05 mm inset from the body end.
# 9 screw positions per guard at 5.08 mm, symmetric about the guard centre. VERIFY against the DWG.
GUARD_C = [-2.05 + 53.03 * (k + 0.5) for k in range(4)]
TERM_Y = 5.7                   # pad row distance from the board edge (front face ~0.5 mm inside)
KEEPOUT = [(8.5, 68.25, 3.5), (199.5, 18.25, 3.5)]   # mounting holes H1/H2 (x, y, radius)


def hole(k, i):
    return GUARD_C[k] + (i - 4) * 5.08


def mm(v):
    return pcbnew.FromMM(v)


# ------------------------------------------------------------------ netlist
def netlist():
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "n")
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "-o", out, SCH],
                       check=True, capture_output=True)
        t = kisch.parse(open(out).read())
    comps = {}
    for c in kisch.find(kisch.find1(t, "components"), "comp"):
        ref = kisch.find1(c, "ref")[1]
        sp = kisch.find1(c, "sheetpath")
        comps[ref] = dict(
            value=kisch.find1(c, "value")[1],
            footprint=kisch.find1(c, "footprint")[1] if kisch.find1(c, "footprint") else "",
            sheet=kisch.find1(sp, "names")[1], sheet_ts=kisch.find1(sp, "tstamps")[1],
            ts=kisch.find1(c, "tstamps")[1],
            fields={kisch.find1(f, "name")[1]: (f[2] if len(f) > 2 else "")
                    for f in kisch.find(kisch.find1(c, "fields") or [], "field")},
            dnp=any(kisch.find1(pr, "name")[1] == "dnp" for pr in kisch.find(c, "property")),
        )
    pins = {}
    for n in kisch.find(kisch.find1(t, "nets"), "net"):
        name = kisch.find1(n, "name")[1]
        for node in kisch.find(n, "node"):
            pins[(kisch.find1(node, "ref")[1], kisch.find1(node, "pin")[1])] = name
    return comps, pins


# ------------------------------------------------------------------ board building
class Placer:
    def __init__(self, board):
        self.b = board
        self.fps = {}
        self.placed = set()
        self.rects = []        # occupied courtyard rects (x0, y0, x1, y1), board-relative

    def bbox(self, fp):
        bb = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
        if bb.GetWidth() == 0:
            bb = fp.GetBoundingBox(False)
        return (pcbnew.ToMM(bb.GetX()) - OX, pcbnew.ToMM(bb.GetY()) - OY,
                pcbnew.ToMM(bb.GetRight()) - OX, pcbnew.ToMM(bb.GetBottom()) - OY)

    def place(self, ref, x, y, rot=0):
        fp = self.fps[ref]
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(pcbnew.VECTOR2I(mm(OX + x), mm(OY + y)))
        self.placed.add(ref)
        self.rects.append(self.bbox(fp))

    def size(self, ref, rot):
        fp = self.fps[ref]
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(pcbnew.VECTOR2I(0, 0))
        x0, y0, x1, y1 = self.bbox(fp)
        return x1 - x0, y1 - y0, -(x0 + OX), -(y0 + OY)   # w, h, offset of origin inside the box

    def free(self, r, gap=0.25):
        x0, y0, x1, y1 = r
        if x0 < 0.5 or y0 < 0.5 or x1 > W - 0.5 or y1 > H - 0.5:
            return False
        for (a0, b0, a1, b1) in self.rects:
            if x0 < a1 + gap and x1 > a0 - gap and y0 < b1 + gap and y1 > b0 - gap:
                return False
        for (cx, cy, rad) in KEEPOUT:
            if x0 < cx + rad and x1 > cx - rad and y0 < cy + rad and y1 > cy - rad:
                return False
        return True

    _offs = None

    def near(self, ref, tx, ty, region, rots=(0, 90), maxr=30.0, step=0.5, gap=0.25):
        """Place ref at the free spot closest to (tx, ty) inside region."""
        if Placer._offs is None:
            n = int(maxr / step)
            Placer._offs = sorted(((i * step, j * step) for i in range(-n, n + 1) for j in range(-n, n + 1)
                                   if (i * i + j * j) * step * step <= maxr * maxr), key=lambda o: o[0] ** 2 + o[1] ** 2)
        rx0, ry0, rx1, ry1 = region
        dims = [(r,) + self.size(ref, r) for r in rots]
        for dx, dy in Placer._offs:
            for r, w, h, ox, oy in dims:
                x0, y0 = tx + dx - w / 2, ty + dy - h / 2
                if x0 < rx0 or y0 < ry0 or x0 + w > rx1 or y0 + h > ry1:
                    continue
                if self.free((x0, y0, x0 + w, y0 + h), gap):
                    self.place(ref, x0 + ox, y0 + oy, r)
                    return True
        return False

    def pads(self, ref):
        """[(pad number, net, x, y)] board-relative, for a placed footprint."""
        return [(p.GetNumber(), p.GetNetname(), pcbnew.ToMM(p.GetPosition().x) - OX,
                 pcbnew.ToMM(p.GetPosition().y) - OY) for p in self.fps[ref].Pads()]


def build():
    comps, pins = netlist()
    loaded = {}
    for ref, c in sorted(comps.items()):           # load before touching the board (see note below)
        lib, name = c["footprint"].split(":", 1)
        loaded[ref] = pcbnew.FootprintLoad(os.path.join(FPDIR, lib + ".pretty"), name)
    board = pcbnew.LoadBoard(PCB)
    if len([f for f in board.GetFootprints() if f.GetReference() not in ("H1", "H2")]) and "--force" not in sys.argv:
        # one-shot: never overwrite a placed (possibly hand-edited) board. With --force it re-places, but
        # KiCad 10's bindings can crash removing many footprints: restore the scaffold from git instead.
        raise SystemExit(f"{PCB} already has footprints - refusing to re-place (see --force)")
    # removing footprints breaks later FootprintLoad calls in KiCad 10's SWIG layer, hence the order
    for fp in list(board.GetFootprints()):
        if fp.GetReference() not in ("H1", "H2"):
            board.Remove(fp)
    for z in list(board.Zones()):
        board.Remove(z)
    nets = {}
    for name in sorted(set(pins.values())):
        ni = pcbnew.NETINFO_ITEM(board, name)
        board.Add(ni)
        nets[name] = ni
    root_uuid = kisch.find1(kisch.parse(open(SCH).read()), "uuid")[1]
    pl = Placer(board)
    for ref, c in sorted(comps.items()):
        lib, name = c["footprint"].split(":", 1)
        fp = loaded[ref]
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(ref)
        fp.SetValue(c["value"])
        sheet_ts = c["sheet_ts"] if c["sheet_ts"] != "/" else "/"
        fp.SetPath(pcbnew.KIID_PATH(sheet_ts.rstrip("/") + "/" + c["ts"].split()[0]))
        fp.SetSheetname(c["sheet"].strip("/") or "Root")
        for k in ("LCSC", "MPN"):
            if c["fields"].get(k):
                f = pcbnew.PCB_FIELD(fp, pcbnew.FIELD_T_USER, k)
                f.SetText(c["fields"][k]); f.SetVisible(False)
                fp.Add(f)
        if c["dnp"]:
            fp.SetDNP(True)
        for pad in fp.Pads():
            n = pins.get((ref, pad.GetNumber()))
            if n:
                pad.SetNet(nets[n])
        board.Add(fp)
        fp.SetPosition(pcbnew.VECTOR2I(mm(OX - 20), mm(OY - 20)))
        pl.fps[ref] = fp
    for h in ("H1", "H2"):
        f = board.FindFootprintByReference(h)
        if f:
            pl.rects.append(pl.bbox(f))
            f.SetBoardOnly(True)               # mechanical holes: no schematic symbol, not in BOM/CPL
            f.SetExcludedFromBOM(True)
            f.SetExcludedFromPosFiles(True)
    return board, comps, pins, pl


# ------------------------------------------------------------------ placement
def by_sheet(comps, sheet):
    return [r for r, c in sorted(comps.items(), key=lambda kv: (kv[0][0], int(''.join(ch for ch in kv[0] if ch.isdigit()) or 0)))
            if c["sheet"] == sheet]


def nets_of(pins, ref):
    return {n.rsplit("/", 1)[-1] for (r, p), n in pins.items() if r == ref}


POWER = {"GND", "+3V3", "+24V", "+3.3VA"}
REGIONS = {
    "/Power/": (0.5, 36.5, 54, 76.5),
    "/Comms/": (36, 56, 58, 76.5),
    "/Digital Outputs/": (54, 54, 170, 76.5),
    "/Digital Inputs/": (0.5, 8, 207.5, 37),
    "/MCU/": (120, 36.5, 175, 62),
    "/Data Flash/": (56, 36.5, 150, 62),
    "/Front Link & Debug/": (56, 36.5, 148, 62),
    "/Ethernet/": (166, 36.5, 207.5, 76.5),
}


# extra courtyard spacing where autorouting needs channels (the PHY's 0.5 mm QFN is ringed by passives)
GAPS = {"/Ethernet/": 1.2}


def place_all(board, comps, pins, pl):
    signets = {}
    for (r, p), n in pins.items():
        signets.setdefault(r, set()).add(n)
    short = {r: {n.rsplit("/", 1)[-1] for n in ns} for r, ns in signets.items()}

    # --- terminals on the guard grid
    for k in range(4):                                   # top edge: inputs, pin 1 leftmost
        pl.place(f"J{501 + k}", hole(k, 0), TERM_Y, 0)
    yb = H - TERM_Y                                      # bottom edge, rotated 180 (pin 1 rightmost)
    pl.place("J101", hole(0, 4), yb, 180)                # +24V +24V 0V 0V FE
    pl.place("J701", hole(0, 8), yb, 180)                # A B 0V SHLD
    pl.place("J601", hole(1, 8), yb, 180)                # OUT1-8 0V
    pl.place("J602", hole(2, 8), yb, 180)                # OUT9-16 0V
    pl.place("J301", GUARD_C[3] - 4.44, H - 17.8 + 0.3, 0)   # RJ45, opening on the board edge

    # --- inputs: one column per channel under its terminal pair (group 4 compressed to clear H2)
    who = {}
    for r in by_sheet(comps, "/Digital Inputs/"):
        for n in short[r]:
            who.setdefault(n, []).append(r)
    for n in range(1, 17):
        k, j = (n - 1) // 4, (n - 1) % 4
        xc = hole(k, 0) + 2.54 + j * (8.8 if k == 3 else 10.16)
        tvs = [r for r in who[f"IN{n}"] if r.startswith("D") and r in who.get("GND", [])][0]
        r47 = [r for r in who[f"IN{n}"] if r.startswith("R")][0]
        zen = [r for r in who[f"IN{n}_R"] if r.startswith("D")][0]
        dio = [r for r in who[f"IN{n}_LED"] if r.startswith("D") and r != zen][0]
        pu = [r for r in who[f"DI{n}"] if r.startswith("R")][0]
        cf = [r for r in who[f"DI{n}"] if r.startswith("C")][0]
        pl.place(tvs, xc - 2.4, 13.0, 90)
        pl.place(r47, xc + 2.4, 13.0, 90)
        pl.place(zen, xc - 2.4, 19.0, 90)
        pl.place(dio, xc + 2.4, 19.0, 90)
        pl.place(pu, xc - 1.6, 34.0, 90)
        pl.place(cf, xc + 1.6, 34.0, 90)
    for k in range(4):
        pitch = 8.8 if k == 3 else 10.16
        pl.place(f"U{501 + k}", hole(k, 0) + 2.54 + 1.5 * pitch, 27.0, 90)

    # --- outputs: driver above its four outputs, freewheel diode + cap per output
    who = {}
    for r in by_sheet(comps, "/Digital Outputs/"):
        for n in short[r]:
            who.setdefault(n, []).append(r)
    outx = {m: hole(1 + (m - 1) // 8, (m - 1) % 8) for m in range(1, 17)}
    for c in range(4):
        xs = [outx[4 * c + q] for q in range(1, 5)]
        pl.place(f"U{601 + c}", sum(xs) / 4, 64.0, 0)
        for m in range(4 * c + 1, 4 * c + 5):
            d = [r for r in who[f"OUT{m}"] if r.startswith("D")][0]
            cc = [r for r in who[f"OUT{m}"] if r.startswith("C")][0]
            pl.place(d, outx[m], 71.5, 90)
            pl.place(cc, outx[m] + 2.6, 71.5, 90)

    # --- anchor ICs
    # MCU next to the PHY, rotated so its RMII pins (left side PC1/PA1/PA2 -> bottom-right corner, bottom side
    # PA5/PA7/PC4/PC5 -> right side, right side PB12/PB15 -> top-right corner) face the LAN8742A. At x=158 it
    # sits right of the output drivers U603/U604 (x=132 left their DO lines unroutable underneath it).
    ucx, ucy = 158, 47
    pl.place("U201", ucx, ucy, 90)
    # crystals right at their oscillator pins, before the decouplers claim the space (HSE: PH0/PH1 = 12/13,
    # LSE: PC14/PC15 = 8/9), 3.5 mm outside the pad row
    u = pl.pads("U201")
    for xtal, pa, pb in (("Y201", "12", "13"), ("Y202", "8", "9")):
        (xa, ya), (xb, yb) = [(x, y) for (n, _, x, y) in u if n == pa][0], [(x, y) for (n, _, x, y) in u if n == pb][0]
        mx, my = (xa + xb) / 2, (ya + yb) / 2
        dx, dy = mx - ucx, my - ucy
        m = max(abs(dx), abs(dy))
        assert pl.near(xtal, mx + 3.5 * dx / m, my + 3.5 * dy / m, REGIONS["/MCU/"], rots=(0, 90)), xtal
        # its load caps next to the crystal pads, further out
        for (num, net, px, py) in pl.pads(xtal):
            if not net or net == "GND":
                continue
            caps = [r for r in by_sheet(comps, "/MCU/") if r.startswith("C") and r not in pl.placed
                    and net in signets[r]]
            for c in caps:
                assert pl.near(c, px + 2.0 * dx / m, py + 2.0 * dy / m, REGIONS["/MCU/"]), c
    pl.place("U301", 184, 50, 180)        # PHY above the RJ45; 180 deg: MDI (19-24) faces the jack, RMII (13-18) the MCU
    # MDI 49.9R terminations in a row under the MDI pins, PHY pin order (TXN TXP RXN RXP): at 90 deg pad 2
    # (MDI) faces the PHY, pad 1 (3V3_PHY centre-tap bias) points down, so all four pad-1s share one straight track
    for ref, x in (("R303", 181.6), ("R302", 183.2), ("R305", 184.8), ("R304", 186.4)):
        assert pl.near(ref, x, 55.6, REGIONS["/Ethernet/"], rots=(90,)), ref
    assert pl.near("R301", 188.0, 55.6, REGIONS["/Ethernet/"], rots=(270,))   # RBIAS: pad 1 up, under pin 24
    pl.place("U101", 24, 50, 0)           # buck: pins 1-4 left (BOOT VIN EN RT), 5-8 right (FB COMP GND SW)
    # hot loop per TI SLVSAD9 layout example: Cin at VIN/GND, catch diode at SW, L right of the IC with
    # pad 1 (SW) up next to the IC (270 deg), Vout pad down toward the output caps
    R = REGIONS["/Power/"]
    for ref, tx, ty, rots in (("C108", 18.0, 49.4, (180,)), ("C106", 17.0, 45.8, (180,)), ("C107", 17.0, 53.0, (180,)),
                              ("C109", 24.0, 45.4, (0,)), ("D103", 30.6, 44.6, (0,)), ("L101", 35.5, 50.0, (270,)),
                              ("C112", 41.5, 47.0, (90,)), ("C113", 44.5, 47.0, (90,)), ("C114", 41.5, 52.5, (90,))):
        assert pl.near(ref, tx, ty, R, rots=rots), ref
    pl.place("U701", 47, 66, 90)          # RS-485 next to its terminal

    # --- everything else: nearest free spot to what it connects to
    used = set()                           # (ref, pad) power pins already given a decoupling cap
    caps_at = []                           # (ic, cap value) assignments

    def ic_pads(ref, sheet, reuse=False):
        """Supply-pin targets for a decoupling cap: unused pads of the sheet's ICs on the cap's other net."""
        other = [n for n in signets[ref] if n.rsplit("/", 1)[-1] != "GND"]
        cand = []
        for q in pl.placed:
            if comps.get(q, {}).get("sheet") != sheet or not q.startswith("U"):
                continue
            c = pl.fps[q].GetPosition()
            cx, cy = pcbnew.ToMM(c.x) - OX, pcbnew.ToMM(c.y) - OY
            for (num, n, x, y) in pl.pads(q):
                if n in other and (reuse or (q, num) not in used):
                    d = (x - cx, y - cy)
                    m = max(abs(d[0]), abs(d[1])) or 1
                    cand.append((q, num, x + 2.5 * d[0] / m, y + 2.5 * d[1] / m))
        return cand

    def is_decoupler(ref):
        return ref.startswith("C") and "GND" in short[ref] and len(short[ref]) == 2

    def target(ref, sheet):
        if is_decoupler(ref):
            cand = ic_pads(ref, sheet) or ic_pads(ref, sheet, reuse=True)
            if cand:
                # spread caps of the same value evenly over ICs sharing a rail (e.g. the four output drivers)
                val = comps[ref]["value"]
                cnt = lambda q: sum(1 for (a, b) in caps_at if a == q and b == val)
                q, num, x, y = min(cand, key=lambda c: (cnt(c[0]), c[0], int(c[1]) if c[1].isdigit() else 0))
                caps_at.append((q, val))
                used.add((q, num))
                return x, y
        sig = [n for n in signets[ref] if n.rsplit("/", 1)[-1] not in POWER]
        pts = [(x, y) for q in pl.placed if comps.get(q, {}).get("sheet") == sheet
               for (_, n, x, y) in pl.pads(q) if n in sig and q != ref]
        pts = pts or [(x, y) for q in pl.placed for (_, n, x, y) in pl.pads(q) if n in sig and q != ref]
        if pts:
            return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        pw = [n for n in signets[ref] if n.rsplit("/", 1)[-1] in POWER - {"GND"}]
        cand = []
        for q in pl.placed:
            if comps.get(q, {}).get("sheet") != sheet or q.startswith("J"):
                continue
            for (num, n, x, y) in pl.pads(q):
                if n in pw and (q, num) not in used:
                    c = pl.fps[q].GetPosition()
                    cx, cy = pcbnew.ToMM(c.x) - OX, pcbnew.ToMM(c.y) - OY
                    d = (x - cx, y - cy)
                    m = max(abs(d[0]), abs(d[1])) or 1
                    cand.append((0 if q.startswith("U") else 1, q, num, x + 2.5 * d[0] / m, y + 2.5 * d[1] / m))
        if cand:
            cand.sort(key=lambda c: (c[0], c[1], int(c[2]) if c[2].isdigit() else 0))
            _, q, num, x, y = cand[0]
            used.add((q, num))
            return x, y
        r = REGIONS[sheet]
        return (r[0] + r[2]) / 2, (r[1] + r[3]) / 2

    for sheet in ["/Power/", "/Comms/", "/Digital Outputs/", "/Digital Inputs/", "/MCU/", "/Data Flash/",
                  "/Front Link & Debug/", "/Ethernet/"]:
        todo = [r for r in by_sheet(comps, sheet) if r not in pl.placed]
        deferred = set()

        def pwr_only(r):
            return all(n.rsplit("/", 1)[-1] in POWER for n in signets[r]) or (is_decoupler(r) and bool(
                ic_pads(r, sheet, reuse=True)))

        def area(r):
            w, h, _, _ = pl.size(r, 0)
            return w * h

        def has_supply_pin(r):
            pw = [n for n in signets[r] if n.rsplit("/", 1)[-1] in POWER - {"GND"}]
            return any(n in pw and (q, num) not in used for q in pl.placed
                       if comps.get(q, {}).get("sheet") == sheet and not q.startswith("J")
                       for (num, n, _, _) in pl.pads(q))

        while todo:
            def score(r):
                sig = {n for n in signets[r] if n.rsplit("/", 1)[-1] not in POWER}
                return sum(1 for q in pl.placed for (_, n, _, _) in pl.pads(q) if n in sig)
            # decouplers first (closest to their supply pins), then by connectivity to what is placed
            todo.sort(key=lambda r: (0, area(r), r) if pwr_only(r) and r not in deferred else
                      (1, -score(r), -len(pl.fps[r].Pads()), r))
            r = todo.pop(0)
            if pwr_only(r) and r not in deferred and not has_supply_pin(r) and not ic_pads(r, sheet):
                deferred.add(r)                   # wait until its regulator / ferrite is placed
                todo.append(r)
                continue
            tx, ty = target(r, sheet)
            rg = REGIONS[sheet]                       # pulled toward an off-sheet partner: clamp into the region
            tx, ty = min(max(tx, rg[0] + 2), rg[2] - 2), min(max(ty, rg[1] + 2), rg[3] - 2)
            if not pl.near(r, tx, ty, REGIONS[sheet], gap=GAPS.get(sheet, 0.25)):
                raise SystemExit(f"no room for {r} on {sheet} near ({tx:.1f}, {ty:.1f})")
    missing = [r for r in comps if r not in pl.placed]
    assert not missing, missing


def zones(board):
    outline = [(OX, OY), (OX + W, OY), (OX + W, OY + H), (OX, OY + H)]
    for layer, net in ((pcbnew.In1_Cu, "GND"), (pcbnew.In2_Cu, "+3V3")):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(board.FindNet(net))
        z.SetLocalClearance(mm(0.3))
        z.SetMinThickness(mm(0.2))
        z.SetIsRuleArea(False)
        z.SetZoneName(f"{net}_{board.GetLayerName(layer)}")
        ol = z.Outline()
        ol.NewOutline()
        for x, y in outline:
            ol.Append(mm(x + (0.5 if x == OX else -0.5)), mm(y + (0.5 if y == OY else -0.5)))
        board.Add(z)


def main():
    board, comps, pins, pl = build()
    place_all(board, comps, pins, pl)
    zones(board)
    kiproj.save(board, PCB)
    print(f"placed {len(pl.placed)} footprints, {board.GetNetCount()} nets")


if __name__ == "__main__":
    main()
