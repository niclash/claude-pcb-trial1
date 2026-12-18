#!/usr/bin/env python3
"""Autoroute a board with Freerouting (Specctra DSN/SES round trip), then fill the zones.

Usage: /usr/bin/python3 tools/pcbgen/route.py main|front [--passes N] [--import-only SES]
- Inner layers of the main board are power planes (In1 GND, In2 +3V3): Freerouting only drops vias to them.
- The front board (2 layers) gets GND pours on both sides after routing.
- Existing tracks are kept: pre-route critical nets in KiCad first, Freerouting routes around them.
Freerouting: https://github.com/freerouting/freerouting (v2.6.0 jar, sha256 a2929fe3...785729),
expected at ~/.local/share/freerouting-2.6.0/freerouting-2.6.0.jar or $FREEROUTING_JAR.
"""
import argparse, os, re, subprocess, sys, tempfile

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kiproj  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BOARDS = {"main": "hardware/main-board/office-io-main.kicad_pcb",
          "front": "hardware/front-board/office-io-front.kicad_pcb"}
JAR = os.environ.get("FREEROUTING_JAR",
                     os.path.expanduser("~/.local/share/freerouting-2.6.0/freerouting-2.6.0.jar"))


def gnd_pours(board):
    """Front board: GND pour on both copper layers, 0.5 mm inside the outline."""
    for z in list(board.Zones()):
        board.Remove(z)
    bb = board.GetBoardEdgesBoundingBox()
    inset = pcbnew.FromMM(0.5)
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(board.FindNet("GND"))
        z.SetLocalClearance(pcbnew.FromMM(0.3))
        z.SetMinThickness(pcbnew.FromMM(0.25))
        z.SetZoneName(f"GND_{board.GetLayerName(layer)}")
        ol = z.Outline()
        ol.NewOutline()
        for x, y in ((bb.GetLeft() + inset, bb.GetTop() + inset), (bb.GetRight() - inset, bb.GetTop() + inset),
                     (bb.GetRight() - inset, bb.GetBottom() - inset), (bb.GetLeft() + inset, bb.GetBottom() - inset)):
            ol.Append(int(x), int(y))
        board.Add(z)


def split_net(board, name):
    """Give every pad of a plane net its own private net, together with the fanout stub and via that start
    at it, and drop the net's zones. Each private net is complete, so Freerouting leaves it alone but still
    keeps clear of it. Needed for a plane on a *signal* layer (In2), which Freerouting does not treat as
    connecting anything. Applied to a throw-away copy of the board only."""
    tol = pcbnew.FromMM(0.05)
    tracks = [t for t in board.GetTracks() if t.GetNetname() == name]
    for k, pad in enumerate([p for p in board.GetPads() if p.GetNetname() == name], 1):
        ni = pcbnew.NETINFO_ITEM(board, f"{name}__{k}")
        board.Add(ni)
        pad.SetNet(ni)
        for t in tracks:
            if t.GetClass() == "PCB_TRACK" and (t.GetStart() - pad.GetPosition()).EuclideanNorm() < tol:
                t.SetNet(ni)
                for v in tracks:
                    if v.GetClass() == "PCB_VIA" and (v.GetPosition() - t.GetEnd()).EuclideanNorm() < tol:
                        v.SetNet(ni)
    left = [t for t in tracks if t.GetNetname() == name]
    assert not left, f"{len(left)} {name} items not attached to a pad"
    for z in list(board.Zones()):
        if z.GetNetname() == name:
            board.Remove(z)


def fixed_items(board):
    """Geometry of the pre-routed (fixed) nets: the SES import drops wiring that was (type fix) in the DSN."""
    import preroute
    out = []
    for t in board.GetTracks():
        if t.GetNetname() not in preroute.NETS:
            continue
        if t.GetClass() == "PCB_VIA":
            p = t.GetPosition()              # plain ints: the wrappers point into items the import frees
            out.append(("via", t.GetNetname(), (p.x, p.y), t.GetWidth(pcbnew.F_Cu), t.GetDrill()))
        else:
            s_, e_ = t.GetStart(), t.GetEnd()
            out.append(("seg", t.GetNetname(), (s_.x, s_.y), (e_.x, e_.y), t.GetWidth(), t.GetLayer()))
    return out


def restore(board, items):
    """Adds back the fixed items the import left out (anything already present is kept as is)."""
    have = set()
    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA":
            have.add(("via", t.GetNetname(), t.GetPosition().x, t.GetPosition().y))
        else:
            have.add(("seg", t.GetNetname(), t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y, t.GetLayer()))
    n = 0
    for it in items:
        if it[0] == "via":
            _, net, pos, w, drill = it
            if ("via", net, *pos) in have:
                continue
            v = pcbnew.PCB_VIA(board)
            v.SetPosition(pcbnew.VECTOR2I(*pos))
            v.SetWidth(w)
            v.SetDrill(drill)
            v.SetNet(board.FindNet(net))
            board.Add(v)
        else:
            _, net, s_, e_, w, layer = it
            if ("seg", net, *s_, *e_, layer) in have or ("seg", net, *e_, *s_, layer) in have:
                continue
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(pcbnew.VECTOR2I(*s_))
            t.SetEnd(pcbnew.VECTOR2I(*e_))
            t.SetWidth(w)
            t.SetLayer(layer)
            t.SetNet(board.FindNet(net))
            board.Add(t)
        n += 1
    print(f"restored {n} of {len(items)} pre-routed items the SES left out")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("board", choices=BOARDS)
    ap.add_argument("--passes", type=int, default=40)
    ap.add_argument("--import-only", metavar="SES")
    ap.add_argument("--split-net", default="", help="plane net to hide from the router as private nets")
    ap.add_argument("--trace-net", default="+3V3", help="plane net on a mixed layer that the router connects with "
                    "tracks (main board); its zones are left out of the DSN and poured again afterwards")
    ap.add_argument("--keep", metavar="DIR", help="keep the DSN/SES/log in DIR")
    a = ap.parse_args()
    path = os.path.join(REPO, BOARDS[a.board])
    board = pcbnew.LoadBoard(path)
    split = a.split_net if a.board == "main" else ""
    with tempfile.TemporaryDirectory() as td:
        td = a.keep or td
        os.makedirs(td, exist_ok=True)
        ses = a.import_only
        if not ses:
            dsn, ses = os.path.join(td, "b.dsn"), os.path.join(td, "b.ses")
            tmp = pcbnew.LoadBoard(path)                         # throw-away copy for the export
            if split:
                split_net(tmp, split)
            if a.board == "main" and a.trace_net:
                for z in list(tmp.Zones()):
                    if z.GetNetname() == a.trace_net:
                        tmp.Remove(z)
            assert pcbnew.ExportSpecctraDSN(tmp, dsn)
            # pre-routed critical nets are fixed (Freerouting routes around them, never rips them up);
            # the plane fanout stays movable - freezing it as well left 16 connections unroutable
            import preroute
            fixed = set(preroute.NETS)
            txt = open(dsn).read()
            for n in fixed:
                q = re.escape(n if re.fullmatch(r"[^\s()\"]+", n) else f'"{n}"')
                txt = re.sub(r"(\(net " + q + r"\)\s*)\(type route\)", r"\1(type fix)", txt)
            open(dsn, "w").write(txt)
            with open(os.path.join(td, "freerouting.log"), "w") as log:
                subprocess.run(["java", "-jar", JAR, "--gui.enabled=false", "-de", dsn, "-do", ses,
                                "--router.autorouter.max_passes=" + str(a.passes),
                                "--router.max_threads=" + str(max(1, os.cpu_count() // 2))],
                               check=True, stdout=log, stderr=subprocess.STDOUT)
        if split:                                                # private nets back to the real one
            txt = open(ses).read()
            ses2 = os.path.join(td, "b-merged.ses")
            open(ses2, "w").write(re.sub(re.escape(split) + r"__\d+", lambda m: split, txt))
            ses = ses2
        keep = fixed_items(board) if a.board == "main" else []
        assert pcbnew.ImportSpecctraSES(board, ses), "SES import failed"
        restore(board, keep)
    if a.board == "front":
        gnd_pours(board)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    kiproj.save(board, path)
    print(f"routed {path}: {len(board.GetTracks())} track/via items")


if __name__ == "__main__":
    main()
