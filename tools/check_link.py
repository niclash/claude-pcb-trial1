#!/usr/bin/env python3
"""Check that the main-board / front-board ribbon connectors carry the same net on every pin."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "schgen"))
import verify  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MAIN = ("hardware/main-board/office-io-main.kicad_sch", "J801")
FRONT = ("hardware/front-board/office-io-front.kicad_sch", "J202")


def pins(sch, ref):
    nets = verify.kicad_nets(os.path.join(REPO, sch))
    return {int(p): n.rsplit("/", 1)[-1] for (r, p), n in nets.items() if r == ref}


a, b = pins(*MAIN), pins(*FRONT)
bad = [p for p in range(1, 17) if a.get(p) != b.get(p)]
for p in bad:
    print(f"pin {p}: main {a.get(p)} != front {b.get(p)}")
print("link OK" if not bad else "link MISMATCH")
sys.exit(1 if bad else 0)
