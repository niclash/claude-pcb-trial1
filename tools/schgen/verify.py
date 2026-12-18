"""Verify generated schematics against KiCad's own netlist export.

For every pin the generator connected, KiCad must put it on a net with the intended
name, and no two intended nets may be merged into one KiCad net.
"""
import collections, os, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(__file__))
import kisch  # noqa: E402


def kicad_nets(root_sch):
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "net.xml")
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "-o", out, root_sch],
                       check=True, capture_output=True)
        tree = kisch.parse(open(out).read())
    nets = {}
    for net in kisch.find(kisch.find1(tree, "nets"), "net"):
        name = kisch.find1(net, "name")[1]
        for node in kisch.find(net, "node"):
            nets[(kisch.find1(node, "ref")[1], kisch.find1(node, "pin")[1])] = name
    return nets


def check(board):
    root = os.path.join(board.hwdir, board.project + ".kicad_sch")
    nets = kicad_nets(root)
    errors, groups = [], collections.defaultdict(set)
    count = 0
    for sh in board.sheets:
        for ref, pin, net in sh.expected:
            count += 1
            got = nets.get((ref, pin))
            if got is None:
                errors.append(f"{ref}:{pin} missing from KiCad netlist"); continue
            base = got.rsplit("/", 1)[-1]
            if net is None:
                if not got.startswith("unconnected-") and "Net-(" not in got:
                    errors.append(f"{ref}:{pin} expected NC, got {got}")
                continue
            if base != net:
                errors.append(f"{ref}:{pin} expected {net}, got {got}")
            groups[got].add(net)
    for got, names in groups.items():
        if len(names) > 1:
            errors.append(f"KiCad net {got} merges {sorted(names)}")
    print(f"verify: {count} pin connections checked, {len(errors)} errors")
    for e in errors[:60]:
        print("  ERROR", e)
    return not errors


def erc(root_sch):
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "erc.rpt")
        subprocess.run(["kicad-cli", "sch", "erc", "--severity-all", "-o", out, root_sch], capture_output=True)
        return open(out).read()
