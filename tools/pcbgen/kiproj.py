"""Save a board without letting pcbnew touch its .kicad_pro.

KiCad 10's Python BOARD.Save() sometimes rewrites the project file with stale settings (seen twice: net
classes and design rules reverted to an older state). The project file is the source of truth for rules,
so every script saves through this helper, which restores the .kicad_pro byte for byte afterwards.
"""
import os


def save(board, path):
    pro = os.path.splitext(path)[0] + ".kicad_pro"
    keep = open(pro, "rb").read() if os.path.exists(pro) else None
    board.Save(path)
    if keep is not None:
        open(pro, "wb").write(keep)
