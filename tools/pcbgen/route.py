#!/usr/bin/env python3
"""Autoroute a board with Freerouting (Specctra DSN/SES round trip), then fill the zones.

Usage: /usr/bin/python3 tools/pcbgen/route.py main|front [--passes N] [--import-only SES]
- Inner layers of the main board are power planes (In1 GND, In2 +3V3): Freerouting only drops vias to them.
- The front board (2 layers) gets GND pours on both sides after routing.
- Existing tracks are kept: pre-route critical nets in KiCad first, Freerouting routes around them.
Freerouting: https://github.com/freerouting/freerouting (v2.6.0 jar, sha256 a2929fe3...785729),
expected at ~/.local/share/freerouting-2.6.0/freerouting-2.6.0.jar or $FREEROUTING_JAR.
"""
import argparse, os, subprocess, sys, tempfile

import pcbnew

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("board", choices=BOARDS)
    ap.add_argument("--passes", type=int, default=40)
    ap.add_argument("--import-only", metavar="SES")
    a = ap.parse_args()
    path = os.path.join(REPO, BOARDS[a.board])
    board = pcbnew.LoadBoard(path)
    with tempfile.TemporaryDirectory() as td:
        ses = a.import_only
        if not ses:
            dsn, ses = os.path.join(td, "b.dsn"), os.path.join(td, "b.ses")
            assert pcbnew.ExportSpecctraDSN(board, dsn)
            subprocess.run(["java", "-jar", JAR, "--gui.enabled=false", "-de", dsn, "-do", ses,
                            "-mp", str(a.passes), "-mt", str(max(1, os.cpu_count() // 2))], check=True)
        assert pcbnew.ImportSpecctraSES(board, ses), "SES import failed"
    if a.board == "front":
        gnd_pours(board)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    board.Save(path)
    print(f"routed {path}: {len(board.GetTracks())} track/via items")


if __name__ == "__main__":
    main()
