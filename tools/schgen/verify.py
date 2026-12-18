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


def single_pin_nets(root_sch):
    """Nets with exactly one pin (a dangling/misspelled label). NC pins are excluded."""
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "net")
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "-o", out, root_sch],
                       check=True, capture_output=True)
        tree = kisch.parse(open(out).read())
    bad = []
    for net in kisch.find(kisch.find1(tree, "nets"), "net"):
        name = kisch.find1(net, "name")[1]
        nodes = kisch.find(net, "node")
        if len(nodes) == 1 and not name.startswith("unconnected-"):
            n = nodes[0]
            bad.append(f"{name} ({kisch.find1(n, 'ref')[1]}:{kisch.find1(n, 'pin')[1]})")
    return bad


def missing_footprints(board, fp_dir="/usr/share/kicad/footprints"):
    bad = set()
    for sh in board.sheets:
        for inst in sh.instances:
            fp = inst.footprint
            if not fp or inst.ref.startswith("#"):
                if not inst.ref.startswith("#"):
                    bad.add(f"{inst.ref}: no footprint")
                continue
            lib, name = fp.split(":", 1)
            if not os.path.exists(os.path.join(fp_dir, lib + ".pretty", name + ".kicad_mod")):
                bad.add(f"{inst.ref}: {fp}")
    return sorted(bad)
