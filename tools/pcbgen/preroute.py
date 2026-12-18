#!/usr/bin/env python3
"""Pre-route short critical nets on F.Cu before autorouting (run after fanout.py, before route.py).

Each listed net's pads are joined in a minimum spanning tree; every link is drawn as a straight track or a
single 45-degree dogleg, at the net class width, only where it clears all other-net copper (pads, tracks,
vias). Links that do not fit are reported and left to the autorouter. route.py marks all existing tracks
as fixed, so the autorouter keeps these.
Usage: /usr/bin/python3 tools/pcbgen/preroute.py
"""
import math, os, sys

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kiproj  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PCB = os.path.join(REPO, "hardware/main-board/office-io-main.kicad_pcb")
NETS = [
    "/Power/BUCK_SW", "/Power/BUCK_BOOT",                                # buck switch node and boot cap
    "/MCU/HSE_IN", "/MCU/HSE_OUT", "/MCU/LSE_IN", "/MCU/LSE_OUT",        # crystals: short, no vias
    "/MCU/VCAP1", "/MCU/VCAP2",                                          # core regulator caps
    "/Ethernet/MDI_TXP", "/Ethernet/MDI_TXN", "/Ethernet/MDI_RXP", "/Ethernet/MDI_RXN",
    "/Ethernet/PHY_REFCLKO", "/Ethernet/PHY_XI", "/Ethernet/PHY_XO", "/Ethernet/PHY_RBIAS",
    "/Ethernet/3V3_PHY",                                 # after MDI: termination bias row + centre taps
    "DO_FAULT1", "DO_FAULT2", "DO_FAULT3", "DO_FAULT4",                  # ST1-4 wire-OR: adjacent pins
    "/Power/BUCK_FB", "/Power/BUCK_COMP", "/Power/BUCK_COMP_RC", "/Power/BUCK_EN", "/Power/BUCK_RT",
]
TO, MM = pcbnew.ToMM, pcbnew.FromMM
MAX_LINK = 15.0          # mm: only short local links are pre-routed ...
LONG_OK = {}             # ... except nets listed here (pre-routing long DO lines boxed U604 in: avoid)


def d_box(x, y, b):
    return math.hypot(max(b[0] - x, 0, x - b[2]), max(b[1] - y, 0, y - b[3]))


def d_seg(x, y, a, b):
    vx, vy = b[0] - a[0], b[1] - a[1]
    t = max(0, min(1, ((x - a[0]) * vx + (y - a[1]) * vy) / ((vx * vx + vy * vy) or 1e-9)))
    return math.hypot(x - (a[0] + t * vx), y - (a[1] + t * vy))


def main():
    board = pcbnew.LoadBoard(PCB)

    import fnmatch, json
    pro = json.load(open(os.path.splitext(PCB)[0] + ".kicad_pro"))["net_settings"]
    classes = {c["name"]: c for c in pro["classes"]}

    def nc(net):
        """(track width, clearance) of the net's class, from the project's netclass patterns."""
        name = next((x["netclass"] for x in pro.get("netclass_patterns", [])
                     if fnmatch.fnmatchcase(net, x["pattern"])), "Default")
        c = classes.get(name, classes["Default"])
        return c["track_width"], c["clearance"]

    pads = []         # (net, box) on F.Cu
    for fp in board.GetFootprints():
        for p in fp.Pads():
            if p.IsOnLayer(pcbnew.F_Cu):
                bb = p.GetBoundingBox()
                pads.append((p.GetNetname(), (TO(bb.GetLeft()), TO(bb.GetTop()), TO(bb.GetRight()), TO(bb.GetBottom()))))
    segs, vias = [], []   # (net, a, b, width), (net, x, y, r)
    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA":
            vias.append((t.GetNetname(), TO(t.GetPosition().x), TO(t.GetPosition().y), TO(t.GetWidth(pcbnew.F_Cu)) / 2))
        elif t.GetLayer() == pcbnew.F_Cu:
            segs.append((t.GetNetname(), (TO(t.GetStart().x), TO(t.GetStart().y)), (TO(t.GetEnd().x), TO(t.GetEnd().y)),
                         TO(t.GetWidth())))

    def clear(net, a, b, w, clr):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        k = max(2, int(L / 0.05))
        for i in range(k + 1):
            x, y = a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k
            for (n, bx) in pads:
                if n != net and d_box(x, y, bx) < w / 2 + clr:
                    return False
            for (n, p, q, w2) in segs:
                if n != net and d_seg(x, y, p, q) < w / 2 + w2 / 2 + clr:
                    return False
            for (n, vx, vy, r) in vias:
                if n != net and math.hypot(x - vx, y - vy) < w / 2 + r + clr:
                    return False
        return True

    def point_ok(net, x, y, w, clr, near):
        np_, ns, nv = near
        for (n, bx) in np_:
            if n == net:
                continue                             # own-net copper; other nets are still checked below
            if d_box(x, y, bx) < w / 2 + clr:
                return False
        for (n, p, q, w2) in ns:
            if n != net and d_seg(x, y, p, q) < w / 2 + w2 / 2 + clr:
                return False
        for (n, vx, vy, r) in nv:
            if n != net and math.hypot(x - vx, y - vy) < w / 2 + r + clr:
                return False
        return True

    def astar(net, a, b, w, clr, step=0.1, margin=6.0):
        """Starts from every free grid cell inside pad a, ends on any free cell inside pad b (so fine-pitch
        pads are never missed by grid alignment); the end points are joined to the pad centres."""
        import heapq
        x0, y0 = min(a[0], b[0]) - margin, min(a[1], b[1]) - margin
        x1, y1 = max(a[0], b[0]) + margin, max(a[1], b[1]) + margin
        win = (x0 - 2, y0 - 2, x1 + 2, y1 + 2)
        inwin = lambda bx: bx[0] < win[2] and bx[2] > win[0] and bx[1] < win[3] and bx[3] > win[1]
        near = ([(n, bx) for (n, bx) in pads if inwin(bx)],
                [(n, p, q, w2) for (n, p, q, w2) in segs if inwin((min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])))],
                [(n, vx, vy, r) for (n, vx, vy, r) in vias if inwin((vx - r, vy - r, vx + r, vy + r))])
        nx, ny = int((x1 - x0) / step), int((y1 - y0) / step)
        to_xy = lambda i, j: (x0 + i * step, y0 + j * step)
        cells = lambda bx: [(i, j) for i in range(int((bx[0] - x0) / step), int((bx[2] - x0) / step) + 2)
                            for j in range(int((bx[1] - y0) / step), int((bx[3] - y0) / step) + 2)
                            if d_box(*to_xy(i, j), bx) == 0]
        starts, goals = cells(a[3]), set(cells(b[3]))
        gi, gj = round((b[0] - x0) / step), round((b[1] - y0) / step)
        ok = {}

        def free(i, j):
            if (i, j) not in ok:
                ok[(i, j)] = 0 <= i <= nx and 0 <= j <= ny and point_ok(net, *to_xy(i, j), w, clr, near)
            return ok[(i, j)]
        dirs = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
        h = lambda i, j: math.hypot(i - gi, j - gj)
        starts = [c for c in starts if free(*c)]          # pad cells too close to a neighbour pad are no exits
        goals = {c for c in goals if free(*c)}
        openq = [(h(i, j), 0.0, i, j, -1) for (i, j) in starts]
        heapq.heapify(openq)
        came, cost = {}, {(i, j, -1): 0.0 for (i, j) in starts}
        while openq:
            f, g, i, j, d = heapq.heappop(openq)
            if (i, j) in goals:
                path = [(i, j)]
                key = (i, j, d)
                while key in came:
                    key = came[key]
                    path.append(key[:2])
                path.reverse()
                pts = [to_xy(*path[0])]          # keep only the corners (pad centres added below)
                for k in range(1, len(path) - 1):
                    d1 = (path[k][0] - path[k - 1][0], path[k][1] - path[k - 1][1])
                    d2 = (path[k + 1][0] - path[k][0], path[k + 1][1] - path[k][1])
                    if d1 != d2:
                        pts.append(to_xy(*path[k]))
                pts.append(to_xy(*path[-1]))
                pts = [a[:2]] + pts + [b[:2]]    # inside own pads: the joins to the centres are covered
                segs_ = [(pts[k], pts[k + 1]) for k in range(len(pts) - 1)]
                return [s_ for s_ in segs_ if math.hypot(s_[1][0] - s_[0][0], s_[1][1] - s_[0][1]) > 1e-6]
            if g > cost.get((i, j, d), 1e18):
                continue
            for k, (di, dj) in enumerate(dirs):
                ii, jj = i + di, j + dj
                if not free(ii, jj):
                    continue
                g2 = g + math.hypot(di, dj) + (0 if d in (-1, k) else 2.0)     # bends cost 0.2 mm
                if g2 < cost.get((ii, jj, k), 1e18):
                    cost[(ii, jj, k)] = g2
                    came[(ii, jj, k)] = (i, j, d)
                    heapq.heappush(openq, (g2 + h(ii, jj), g2, ii, jj, k))
        return None

    done, fails = 0, []
    for net in NETS:
        ni = board.FindNet(net)
        if ni is None:
            fails.append(f"{net} (no such net)")
            continue
        w, clr = nc(net)
        clr = max(clr, 0.2)
        def box(p):
            bb = p.GetBoundingBox()
            return (TO(bb.GetLeft()), TO(bb.GetTop()), TO(bb.GetRight()), TO(bb.GetBottom()))
        pts = [(TO(p.GetPosition().x), TO(p.GetPosition().y), f"{p.GetParentFootprint().GetReference()}-{p.GetNumber()}",
                box(p)) for p in board.GetPads() if p.GetNetname() == net and p.IsOnLayer(pcbnew.F_Cu)]
        # Prim's minimum spanning tree
        tree, rest, edges = [pts[0]], pts[1:], []
        while rest:
            a, b = min(((a, b) for a in tree for b in rest), key=lambda e: math.hypot(e[0][0] - e[1][0], e[0][1] - e[1][1]))
            edges.append((a, b))
            tree.append(b)
            rest.remove(b)
        edges.sort(key=lambda e: math.hypot(e[1][0] - e[0][0], e[1][1] - e[0][1]))   # short links first
        for a, b in edges:
            dx, dy = b[0] - a[0], b[1] - a[1]
            if math.hypot(dx, dy) > LONG_OK.get(net, MAX_LINK):   # long links belong to the autorouter
                continue
            # straight, then the two 45-degree doglegs (diagonal first / straight first)
            d = min(abs(dx), abs(dy))
            sx, sy = math.copysign(d, dx), math.copysign(d, dy)
            options = [[(a[:2], b[:2])],
                       [(a[:2], (a[0] + sx, a[1] + sy)), ((a[0] + sx, a[1] + sy), b[:2])],
                       [(a[:2], (b[0] - sx, b[1] - sy)), ((b[0] - sx, b[1] - sy), b[:2])]]
            options = [[s for s in o if math.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1]) > 1e-6] for o in options]
            options = [o for o in options if all(clear(net, p, q, w, clr) for p, q in o)]
            if not options:
                found = astar(net, a, b, w, clr)
                options = [found] if found else []
            for path in options:
                if path:
                    for p, q in path:
                        t = pcbnew.PCB_TRACK(board)
                        t.SetStart(pcbnew.VECTOR2I(MM(p[0]), MM(p[1])))
                        t.SetEnd(pcbnew.VECTOR2I(MM(q[0]), MM(q[1])))
                        t.SetWidth(MM(w))
                        t.SetLayer(pcbnew.F_Cu)
                        t.SetNet(ni)
                        board.Add(t)
                        segs.append((net, p, q, w))
                    done += 1
                    break
            else:
                fails.append(f"{net.rsplit('/', 1)[-1]}:{a[2]}-{b[2]}")
    kiproj.save(board, PCB)
    print(f"preroute: {done} links drawn; left to the autorouter: {' '.join(fails) or 'none'}")


if __name__ == "__main__":
    main()
