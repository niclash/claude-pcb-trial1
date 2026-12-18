#!/usr/bin/env python3
"""Fan out plane nets: give every SMD pad on GND / +3V3 a short stub and a via to its plane (In1 / In2),
before autorouting. ICs without an exposed pad get their vias inward, under the body; everything else
outward. Candidates are checked against all other-net copper and the vias/stubs already added.
Run on an unrouted board. Usage: /usr/bin/python3 tools/pcbgen/fanout.py
"""
import math, os

import sys
import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kiproj  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PCB = os.path.join(REPO, "hardware/main-board/office-io-main.kicad_pcb")
NETS = ("GND", "+3V3")
MM, TO = pcbnew.FromMM, pcbnew.ToMM
VIA_D, VIA_DRILL, STUB_W = 0.6, 0.3, 0.3
SMALL_VIA_D, SMALL_VIA_DRILL, SMALL_STUB_W = 0.45, 0.2, 0.2        # JLCPCB 4-layer capability
CLR = 0.2
HV_NETS = {"/Power/24V_IN", "/Power/24V_F", "/Power/BUCK_SW"}      # 0.3 mm netclass clearance


def pbox(p):
    bb = p.GetBoundingBox()
    return (TO(bb.GetLeft()), TO(bb.GetTop()), TO(bb.GetRight()), TO(bb.GetBottom()))


def d_box(x, y, b):
    dx = max(b[0] - x, 0, x - b[2])
    dy = max(b[1] - y, 0, y - b[3])
    return math.hypot(dx, dy)


def d_seg(x, y, s):
    (ax, ay), (bx, by) = s
    vx, vy = bx - ax, by - ay
    t = max(0, min(1, ((x - ax) * vx + (y - ay) * vy) / ((vx * vx + vy * vy) or 1e-9)))
    return math.hypot(x - (ax + t * vx), y - (ay + t * vy))


def main():
    board = pcbnew.LoadBoard(PCB)
    if any(t.GetClass() == "PCB_TRACK" and t.GetNetname() in NETS for t in board.GetTracks()):
        raise SystemExit("board already has plane-net tracks - fanout already done?")
    edge = board.GetBoardEdgesBoundingBox()
    ex0, ey0, ex1, ey1 = TO(edge.GetLeft()) + 0.6, TO(edge.GetTop()) + 0.6, TO(edge.GetRight()) - 0.6, TO(edge.GetBottom()) - 0.6
    pads = []                    # (net, box, is_tht, layer-is-front)
    for fp in board.GetFootprints():
        for p in fp.Pads():
            tht = p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)
            pads.append((p.GetNetname(), pbox(p), tht, p.IsOnLayer(pcbnew.F_Cu)))
    vias, stubs = [], []          # (net, x, y), (net, ((x0,y0),(x1,y1)))
    netinfo = {n: board.FindNet(n) for n in NETS}
    for t in board.GetTracks():               # pre-routed critical nets are obstacles too
        if t.GetClass() == "PCB_VIA":
            vias.append((t.GetNetname(), TO(t.GetPosition().x), TO(t.GetPosition().y), TO(t.GetWidth(pcbnew.F_Cu))))
        elif t.GetLayer() == pcbnew.F_Cu:
            stubs.append((t.GetNetname(), ((TO(t.GetStart().x), TO(t.GetStart().y)), (TO(t.GetEnd().x), TO(t.GetEnd().y))),
                          TO(t.GetWidth())))

    def clr(net):
        return 0.3 if net in HV_NETS else CLR

    def via_ok(net, x, y, vd=VIA_D, sw=STUB_W):
        if not (ex0 < x < ex1 and ey0 < y < ey1):
            return False
        r = vd / 2
        for (n, b, tht, _) in pads:
            if n != net and d_box(x, y, b) < r + clr(n):
                return False
            if n == net and tht and d_box(x, y, b) < r + 0.3:      # keep off same-net THT holes
                return False
        for (n, vx, vy, d) in vias:
            if math.hypot(x - vx, y - vy) < (r + d / 2 + (CLR if n != net else 0.05)):
                return False
        for (n, s, w) in stubs:
            if n != net and d_seg(x, y, s) < r + w / 2 + max(CLR, clr(n)):
                return False
        return True

    def stub_ok(net, own, x0, y0, x1, y1, sw=STUB_W):
        """own: the pad's own box - stub samples inside it are covered by the pad anyway."""
        L = math.hypot(x1 - x0, y1 - y0)
        k = max(2, int(L / 0.05))
        for i in range(k + 1):
            x, y = x0 + (x1 - x0) * i / k, y0 + (y1 - y0) * i / k
            if d_box(x, y, own) == 0:
                continue
            for (n, b, tht, front) in pads:
                if n != net and front and d_box(x, y, b) < sw / 2 + clr(n):
                    return False
            for (n, vx, vy, d) in vias:
                if n != net and math.hypot(x - vx, y - vy) < d / 2 + sw / 2 + CLR:
                    return False
            for (n, s, w) in stubs:
                if n != net and d_seg(x, y, s) < sw / 2 + w / 2 + max(CLR, clr(n)):
                    return False
        return True

    jobs = []
    for fp in sorted(board.GetFootprints(), key=lambda f: -len(f.Pads())):    # dense ICs first
        c = fp.GetPosition()
        cx, cy = TO(c.x), TO(c.y)
        smd = [p for p in fp.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD]
        has_ep = any(d_box(cx, cy, pbox(p)) == 0 for p in fp.Pads())
        has_tht_gnd = [pbox(p) for p in fp.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
        inward_first = len(fp.Pads()) >= 6 and not has_ep
        for p in smd:
            net = p.GetNetname()
            if net not in NETS or not p.IsOnLayer(pcbnew.F_Cu):
                continue
            pb = pbox(p)
            px, py = (pb[0] + pb[2]) / 2, (pb[1] + pb[3]) / 2
            if any(d_box(px, py, b) == 0 for b in has_tht_gnd):           # EP with its own thermal vias
                continue
            if has_ep and d_box(cx, cy, pb) == 0:                         # the EP itself
                continue
            dx, dy = px - cx, py - cy
            if abs(dx) >= abs(dy):
                ux, uy = (1 if dx > 0 else -1), 0
            else:
                ux, uy = 0, (1 if dy > 0 else -1)
            half = (pb[2] - pb[0]) / 2 if ux else (pb[3] - pb[1]) / 2
            dirs = [(-ux, -uy), (ux, uy)] if inward_first else [(ux, uy), (-ux, -uy)]
            dirs += [(uy, ux), (-uy, -ux)]                                # sideways as a last resort
            ep = [q for q in fp.Pads() if d_box(cx, cy, pbox(q)) == 0 and q.GetNetname() == net] if has_ep else []
            jobs.append(dict(name=f"{fp.GetReference()}-{p.GetNumber()}", ref=fp.GetReference(), net=net,
                             pb=pb, px=px, py=py, half=half, dirs=dirs, ep=pbox(ep[0]) if ep else None))

    def place(job):
        net, pb, px, py = job["net"], job["pb"], job["px"], job["py"]
        if job["ep"]:                         # same-net exposed pad: a short stub into it, no via
            e = job["ep"]
            ex, ey = min(max(px, e[0] + 0.15), e[2] - 0.15), min(max(py, e[1] + 0.15), e[3] - 0.15)
            if stub_ok(net, pb, px, py, ex, ey, SMALL_STUB_W):
                job["via"], job["stub"] = None, (net, ((px, py), (ex, ey)), SMALL_STUB_W)
                stubs.append(job["stub"])
                return True
        # standard 0.6/0.3 via first; 0.45/0.2 via with a 0.2 stub as fallback for fine-pitch pins
        for vd, sw in ((VIA_D, STUB_W), (SMALL_VIA_D, SMALL_STUB_W)):
            for (vx_, vy_) in job["dirs"]:
                for dist in [job["half"] + vd / 2 + 0.15 + 0.25 * i for i in range(16)]:
                    for lat in (0, 0.35, -0.35, 0.7, -0.7, 1.05, -1.05):
                        x = px + vx_ * dist + (-vy_) * lat
                        y = py + vy_ * dist + vx_ * lat
                        if via_ok(net, x, y, vd, sw) and stub_ok(net, pb, px, py, x, y, sw):
                            job["via"], job["stub"] = (net, x, y, vd), (net, ((px, py), (x, y)), sw)
                            vias.append(job["via"])
                            stubs.append(job["stub"])
                            return True
        return False

    def unplace(job):
        v = job.pop("via")
        if v:
            vias.remove(v)
        stubs.remove(job.pop("stub"))

    for job in jobs:
        place(job)
    # retry: free the neighbours of a failed pad, place it first, then re-place them (revert if worse)
    for job in [j for j in jobs if "via" not in j]:
        nb = [k for k in jobs if k is not job and k["ref"] == job["ref"] and "via" in k
              and math.hypot(k["px"] - job["px"], k["py"] - job["py"]) < 1.6]
        saved = [(k, k["via"], k["stub"]) for k in nb]
        for k in nb:
            unplace(k)
        if place(job) and all(place(k) for k in nb):
            continue
        for k in [job] + nb:
            if "via" in k:
                unplace(k)
        for k, v, st in saved:
            k["via"], k["stub"] = v, st
            if v:
                vias.append(v)
            stubs.append(st)

    for job in jobs:
        if "via" not in job:
            continue
        (_, ((px, py), (x, y)), sw) = job["stub"]
        net = job["net"]
        if job["via"]:
            vd = job["via"][3]
            v = pcbnew.PCB_VIA(board)
            v.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))
            v.SetWidth(MM(vd))
            v.SetDrill(MM(VIA_DRILL if vd == VIA_D else SMALL_VIA_DRILL))
            v.SetNet(netinfo[net])
            board.Add(v)
        t = pcbnew.PCB_TRACK(board)
        t.SetStart(pcbnew.VECTOR2I(MM(px), MM(py)))
        t.SetEnd(pcbnew.VECTOR2I(MM(x), MM(y)))
        t.SetWidth(MM(sw))
        t.SetLayer(pcbnew.F_Cu)
        t.SetNet(netinfo[net])
        board.Add(t)
    fails = [j["name"] for j in jobs if "via" not in j]
    done, failed = len(jobs) - len(fails), len(fails)
    kiproj.save(board, PCB)
    print(f"fanout: {done} pads given vias, {failed} without room: {' '.join(fails)}")


if __name__ == "__main__":
    main()
