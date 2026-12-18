"""Minimal KiCad 10 schematic writer used to bootstrap the office-io schematics.

Symbols come from the installed KiCad libraries (or the project library). Pins are
connected by placing net labels / power symbols exactly on pin endpoints, so no
wires are needed. Connectivity is verified afterwards against KiCad's own netlist
export (see verify.py), not trusted from this code.

WARNING: once the schematics are edited by hand in KiCad, do not regenerate them.
"""
import math, os, re, uuid as _uuid

KICAD_SYM_DIR = "/usr/share/kicad/symbols"
GRID = 1.27


def uid():
    return str(_uuid.uuid4())


# ----------------------------------------------------------------- s-expressions
class Q(str):
    """Quoted string atom."""


def parse(text):
    tokens = re.finditer(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+', text)
    stack, cur = [], []
    for m in tokens:
        t = m.group(0)
        if t == "(":
            stack.append(cur); cur = []
        elif t == ")":
            done = cur; cur = stack.pop(); cur.append(done)
        elif t.startswith('"'):
            cur.append(Q(t[1:-1].replace('\\"', '"').replace("\\\\", "\\")))
        else:
            cur.append(t)
    return cur[0]


def dump(node, ind=0):
    if isinstance(node, Q):
        return '"' + node.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
    if isinstance(node, str):
        return node
    if isinstance(node, (int, float)):
        return fmt(node)
    simple = all(not isinstance(c, list) for c in node)
    if simple:
        return "(" + " ".join(dump(c) for c in node) + ")"
    out = "(" + dump(node[0])
    for c in node[1:]:
        if isinstance(c, list):
            out += "\n" + "\t" * (ind + 1) + dump(c, ind + 1)
        else:
            out += " " + dump(c)
    return out + "\n" + "\t" * ind + ")"


def fmt(v):
    if isinstance(v, str):
        return v
    s = ("%.4f" % v).rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def find(node, head):
    return [c for c in node if isinstance(c, list) and c and c[0] == head]


def find1(node, head):
    r = find(node, head)
    return r[0] if r else None


# ----------------------------------------------------------------- libraries
class Pin:
    def __init__(self, number, name, etype, unit, x, y, angle, hidden):
        self.number, self.name, self.etype, self.unit = number, name, etype, unit
        self.x, self.y, self.angle, self.hidden = x, y, angle, hidden

    def __repr__(self):
        return f"Pin({self.number} {self.name} {self.etype} u{self.unit})"


class SymbolDef:
    def __init__(self, lib_id, node):
        self.lib_id = lib_id
        self.node = node
        self.pins = []
        self.units = set()
        self.props = {p[1]: p[2] for p in find(node, "property")}
        for sub in find(node, "symbol"):
            m = re.match(r"^.*_(\d+)_(\d+)$", sub[1])
            unit, style = int(m.group(1)), int(m.group(2))
            if style == 2:
                continue
            if unit:
                self.units.add(unit)
            for p in find(sub, "pin"):
                at = find1(p, "at")
                hidden = "hide" in p or any(isinstance(c, list) and c[:2] == ["hide", "yes"] for c in p)
                self.pins.append(Pin(find1(p, "number")[1], find1(p, "name")[1], p[1], unit,
                                     float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0, hidden))
        self.power = find1(node, "power") is not None

    def pins_for_unit(self, unit):
        return [p for p in self.pins if p.unit in (0, unit)]


class Libs:
    def __init__(self, extra=None):
        self.extra = extra or {}      # nickname -> path
        self.cache = {}
        self.defs = {}

    def _lib(self, nick):
        if nick not in self.cache:
            path = self.extra.get(nick) or os.path.join(KICAD_SYM_DIR, nick + ".kicad_sym")
            root = parse(open(path).read())
            self.cache[nick] = {s[1]: s for s in find(root, "symbol")}
        return self.cache[nick]

    def get(self, lib_id):
        if lib_id in self.defs:
            return self.defs[lib_id]
        nick, name = lib_id.split(":", 1)
        lib = self._lib(nick)
        node = lib[name]
        ext = find1(node, "extends")
        if ext:  # flatten derived symbol
            parent = lib[ext[1]]
            child_props = {p[1]: p for p in find(node, "property")}
            flat = [c for c in parent if not (isinstance(c, list) and c[0] == "property")]
            flat[1] = Q(name)
            new = []
            for c in flat:
                if isinstance(c, list) and c[0] == "symbol":
                    c = [c[0], Q(c[1].replace(ext[1], name, 1))] + c[2:]
                new.append(c)
            pprops = {p[1]: p for p in find(parent, "property")}
            pprops.update(child_props)
            # properties go right after the header atoms/flags
            idx = next(i for i, c in enumerate(new) if isinstance(c, list) and c[0] == "symbol")
            node = new[:idx] + list(pprops.values()) + new[idx:]
        node = [node[0], Q(lib_id)] + node[2:]
        d = SymbolDef(lib_id, node)
        self.defs[lib_id] = d
        return d


# ----------------------------------------------------------------- geometry
def transform(px, py, at, rot, mirror=None):
    """Library pin coordinate -> schematic coordinate (KiCad: lib y up, sch y down)."""
    x, y = px, py
    if mirror == "x":
        y = -y
    elif mirror == "y":
        x = -x
    r = math.radians(rot)
    xr = x * math.cos(r) - y * math.sin(r)
    yr = x * math.sin(r) + y * math.cos(r)
    return (round(at[0] + xr, 4), round(at[1] - yr, 4))


def snap(v):
    return round(round(v / GRID) * GRID, 4)


# ----------------------------------------------------------------- sheet
class Instance:
    def __init__(self, sheet, sdef, ref, value, at, rot, unit, fields, footprint, mirror=None, dnp=False):
        self.sheet, self.sdef, self.ref, self.value = sheet, sdef, ref, value
        self.at, self.rot, self.unit, self.fields = at, rot, unit, fields
        self.footprint, self.mirror, self.dnp = footprint, mirror, dnp
        # deterministic symbol UUID: regenerating keeps the schematic <-> PCB links intact
        key = f"{os.path.basename(sheet.path)}/{ref}/{unit}"
        self.uuid = str(_uuid.uuid5(_uuid.NAMESPACE_URL, "office-io/" + key)) if not ref.startswith("#") else uid()
        self.done = set()

    def pin(self, key):
        cands = [p for p in self.sdef.pins_for_unit(self.unit) if p.number == key]
        if not cands:
            cands = [p for p in self.sdef.pins_for_unit(self.unit) if p.name == key]
        if not cands:
            cands = [p for p in self.sdef.pins_for_unit(self.unit) if p.name.split("(")[0] == key]
        if not cands:
            raise KeyError(f"{self.ref}: no pin {key!r} in {self.sdef.lib_id} unit {self.unit}")
        return cands

    def endpoint(self, p):
        return transform(p.x, p.y, self.at, self.rot, self.mirror)

    def out_angle(self, p):
        """Direction (deg, schematic, 0=right, 90=up) pointing away from the body."""
        a = (p.angle + 180) % 360
        if self.mirror == "y":
            a = (180 - a) % 360
        elif self.mirror == "x":
            a = (-a) % 360
        return (a + self.rot) % 360


class Sheet:
    def __init__(self, path, title, project, root_uuid, sheet_uuid, libs, paper="A3", page="1", file_uuid=None):
        self.path, self.title, self.project = path, title, project
        self.file_uuid = file_uuid or uid()
        self.root_uuid, self.sheet_uuid, self.libs = root_uuid, sheet_uuid, libs
        self.paper, self.page = paper, page
        self.instances, self.items = [], []
        self.points = {}            # endpoint -> description (collision check)
        self.expected = []          # (ref, pin_number, net)
        self.pwr_count = 0
        self.texts = []

    # ---- placement
    def add(self, lib_id, ref, value, at, rot=0, unit=1, footprint="", fields=None, mirror=None, dnp=False):
        sdef = self.libs.get(lib_id)
        at = (snap(at[0]), snap(at[1]))
        inst = Instance(self, sdef, ref, value, at, rot, unit, dict(fields or {}), footprint, mirror, dnp)
        for p in sdef.pins_for_unit(unit):
            pt = inst.endpoint(p)
            if pt in self.points and not self.points[pt].startswith(ref + ":"):
                raise ValueError(f"{self.path}: pin {ref}:{p.number} at {pt} collides with {self.points[pt]}")
            self.points[pt] = f"{ref}:{p.number}"
        self.instances.append(inst)
        return inst

    # ---- connections
    def _mark(self, inst, p, net):
        inst.done.add(p.number)
        self.expected.append((inst.ref, p.number, net))

    def _uniq(self, inst, key):
        """Pins matching key, grouped by endpoint: [(visible_pin, [stacked pins])]."""
        groups = {}
        for p in inst.pin(key):
            groups.setdefault(inst.endpoint(p), []).append(p)
        return [(g[0], g[1:]) for g in groups.values()]

    def label(self, inst, key, net, glob=False, shape="bidirectional"):
        for p, dups in self._uniq(inst, key):
            for d in dups:
                self._mark(inst, d, net)
            x, y = inst.endpoint(p)
            a = inst.out_angle(p)
            # KiCad text angle for labels: 0 = right, 180 = left, 90 = up, 270 = down
            lrot = {0: 0, 90: 90, 180: 180, 270: 270}[a]
            just = "left" if lrot in (0, 90) else "right"
            if glob:
                self.items.append(["global_label", Q(net), ["shape", shape], ["at", x, y, lrot],
                                   ["fields_autoplaced", "yes"],
                                   ["effects", ["font", ["size", 1.27, 1.27]], ["justify", just]],
                                   ["uuid", Q(uid())],
                                   ["property", Q("Intersheetrefs"), Q("${INTERSHEET_REFS}"), ["at", x, y, 0],
                                    ["effects", ["font", ["size", 1.27, 1.27]], ["hide", "yes"]]]])
            else:
                self.items.append(["label", Q(net), ["at", x, y, lrot],
                                   ["effects", ["font", ["size", 1.27, 1.27]], ["justify", just, "bottom"]],
                                   ["uuid", Q(uid())]])
            self._mark(inst, p, net)

    def glabel(self, inst, key, net, shape="bidirectional"):
        self.label(inst, key, net, glob=True, shape=shape)

    def power(self, inst, key, net):
        """Attach a power symbol (power:<net>) to a pin, oriented away from the body."""
        lib_id = "power:" + net
        sdef = self.libs.get(lib_id)
        for p, dups in self._uniq(inst, key):
            for d in dups:
                self._mark(inst, d, net)
            x, y = inst.endpoint(p)
            a = inst.out_angle(p)
            ground = net.upper().startswith("GND") or net in ("Earth", "PE")
            # power symbol graphics point up (supply) or down (ground) at rot 0
            if ground:
                rot = {270: 0, 0: 90, 90: 180, 180: 270}[a]
            else:
                rot = {90: 0, 180: 90, 270: 180, 0: 270}[a]
            self.pwr_count += 1
            ref = "#PWR%03d" % self.pwr_count
            pi = Instance(self, sdef, ref, net, (x, y), rot, 1, {}, "")
            pi.done = {pp.number for pp in sdef.pins}
            self.instances.append(pi)
            self._mark(inst, p, net)

    def flag(self, inst, key):
        """PWR_FLAG on a pin (marks a net as driven for ERC)."""
        sdef = self.libs.get("power:PWR_FLAG")
        for p in inst.pin(key):
            x, y = inst.endpoint(p)
            self.pwr_count += 1
            pi = Instance(self, sdef, "#FLG%03d" % self.pwr_count, "PWR_FLAG", (x, y),
                          {90: 0, 180: 90, 270: 180, 0: 270}[inst.out_angle(p)], 1, {}, "")
            pi.done = {pp.number for pp in sdef.pins}
            self.instances.append(pi)
            inst.done.add(p.number)

    def nc(self, inst, *keys):
        for key in keys:
            for p, dups in self._uniq(inst, key):
                for d in dups:
                    self._mark(inst, d, None)
                x, y = inst.endpoint(p)
                self.items.append(["no_connect", ["at", x, y], ["uuid", Q(uid())]])
                inst.done.add(p.number)
                self.expected.append((inst.ref, p.number, None))

    def text(self, s, at, size=1.8):
        self.items.append(["text", Q(s), ["exclude_from_sim", "no"], ["at", at[0], at[1], 0],
                           ["effects", ["font", ["size", size, size]], ["justify", "left", "top"]],
                           ["uuid", Q(uid())]])

    # ---- checks / output
    def check_complete(self):
        missing = []
        for inst in self.instances:
            for p in inst.sdef.pins_for_unit(inst.unit):
                if p.number not in inst.done and p.etype != "no_connect":
                    missing.append(f"{inst.ref}:{p.number}({p.name})")
        if missing:
            raise ValueError(f"{self.path}: unhandled pins: {' '.join(missing)}")

    def _sym_node(self, inst):
        x, y = inst.at
        n = ["symbol", ["lib_id", Q(inst.sdef.lib_id)], ["at", x, y, inst.rot]]
        if inst.mirror:
            n.append(["mirror", inst.mirror])
        n += [["unit", inst.unit], ["body_style", 1], ["exclude_from_sim", "no"],
              ["in_bom", "no" if inst.ref.startswith("#") else "yes"],
              ["on_board", "no" if inst.ref.startswith("#") else "yes"],
              ["in_pos_files", "no" if inst.ref.startswith("#") else "yes"],
              ["dnp", "yes" if inst.dnp else "no"], ["uuid", Q(inst.uuid)]]
        is_pwr = inst.ref.startswith("#")
        props = [("Reference", inst.ref, (x + 2.54, y - 2.54), is_pwr),
                 ("Value", inst.value, (x + 2.54, y + 2.54) if not is_pwr else (x, y + 3.5), inst.ref.startswith("#FLG")),
                 ("Footprint", inst.footprint, (x, y), True),
                 ("Datasheet", inst.sdef.props.get("Datasheet", ""), (x, y), True),
                 ("Description", inst.sdef.props.get("Description", ""), (x, y), True)]
        for k, v in inst.fields.items():
            props.append((k, v, (x, y), True))
        for name, val, (px, py), hide in props:
            e = ["effects", ["font", ["size", 1.27, 1.27]]]
            if hide:
                e.append(["hide", "yes"])
            n.append(["property", Q(name), Q(val), ["at", px, py, 0], e])
        for p in inst.sdef.pins_for_unit(inst.unit):
            n.append(["pin", Q(p.number), ["uuid", Q(uid())]])
        path = "/" + self.root_uuid + ("/" + self.sheet_uuid if self.sheet_uuid else "")
        n.append(["instances", ["project", Q(self.project),
                                ["path", Q(path), ["reference", Q(inst.ref)], ["unit", inst.unit]]]])
        return n

    def write(self):
        self.check_complete()
        used = []
        for inst in self.instances:
            if inst.sdef.lib_id not in used:
                used.append(inst.sdef.lib_id)
        root = ["kicad_sch", ["version", 20260306], ["generator", Q("eeschema")],
                ["generator_version", Q("10.0")], ["uuid", Q(self.file_uuid if self.sheet_uuid else self.root_uuid)],
                ["paper", Q(self.paper)],
                ["title_block", ["title", Q(self.title)], ["date", Q("2026-12-18")], ["rev", Q("0.1")],
                 ["company", Q("Office IO Controller")],
                 ["comment", 1, Q("Generated by tools/schgen - verified against KiCad netlist")]],
                ["lib_symbols"] + [self.libs.get(l).node for l in used]]
        root += self.items
        root += [self._sym_node(i) for i in self.instances]
        if not self.sheet_uuid:
            root.append(["sheet_instances", ["path", Q("/"), ["page", Q("1")]]])
        root.append(["embedded_fonts", "no"])
        with open(self.path, "w") as f:
            f.write(dump(root) + "\n")


# ----------------------------------------------------------------- symbol builder
def make_symbol(name, left, right, top=(), bottom=(), footprint="", datasheet="", description="",
                ref="U", value=None, hidden_nc=()):
    """Build a rectangular IC symbol. Each side is a list of (number(s), name, etype) or None (gap).
    A tuple of numbers stacks pins on the same position (first visible, rest hidden)."""
    P = 2.54
    n_lr = max(len(left), len(right))
    n_tb = max(len(top), len(bottom), 1)
    w = max(4, n_tb + 3) * P * 2 / 2 * 2
    w = round(max(15.24, (n_tb + 3) * P) / P) * P
    h = (n_lr + 1) * P
    x0, y0 = -w / 2, h / 2
    body = [["rectangle", ["start", x0, y0], ["end", -x0, -y0],
             ["stroke", ["width", 0.254], ["type", "default"]], ["fill", ["type", "background"]]]]
    pins = []

    def add_side(items, side):
        for i, it in enumerate(items):
            if it is None:
                continue
            nums, pname, etype = it
            if isinstance(nums, str):
                nums = (nums,)
            if side == "L":
                x, y, a = x0 - 2 * P, y0 - (i + 1) * P, 0
            elif side == "R":
                x, y, a = -x0 + 2 * P, y0 - (i + 1) * P, 180
            elif side == "T":
                x, y, a = (i - (len(items) - 1) / 2) * P, y0 + 2 * P, 270
            else:
                x, y, a = (i - (len(items) - 1) / 2) * P, -y0 - 2 * P, 90
            x, y = round(x / 1.27) * 1.27, round(y / 1.27) * 1.27
            for k, num in enumerate(nums):
                # stacked duplicates are passive: hidden power_in pins would form implicit global nets
                pin = ["pin", etype if k == 0 else "passive", "line", ["at", round(x, 4), round(y, 4), a],
                       ["length", 2 * P]]
                if k > 0:
                    pin.append(["hide", "yes"])
                pin += [["name", Q(pname), ["effects", ["font", ["size", 1.27, 1.27]]]],
                        ["number", Q(num), ["effects", ["font", ["size", 1.27, 1.27]]]]]
                pins.append(pin)

    add_side(left, "L"); add_side(right, "R"); add_side(top, "T"); add_side(bottom, "B")
    for num in hidden_nc:
        pins.append(["pin", "no_connect", "line", ["at", 0, 0, 0], ["length", 0], ["hide", "yes"],
                     ["name", Q("NC"), ["effects", ["font", ["size", 1.27, 1.27]]]],
                     ["number", Q(num), ["effects", ["font", ["size", 1.27, 1.27]]]]])

    def prop(k, v, y, hide=False):
        e = ["effects", ["font", ["size", 1.27, 1.27]]]
        if hide:
            e.append(["hide", "yes"])
        return ["property", Q(k), Q(v), ["at", 0, y, 0], e]
    return ["symbol", Q(name), ["exclude_from_sim", "no"], ["in_bom", "yes"], ["on_board", "yes"],
            prop("Reference", ref, y0 + 3 * P + 1.27), prop("Value", value or name, -y0 - 3 * P - 1.27),
            prop("Footprint", footprint, 0, True), prop("Datasheet", datasheet, 0, True),
            prop("Description", description, 0, True),
            ["symbol", Q(name + "_0_1")] + body,
            ["symbol", Q(name + "_1_1")] + pins,
            ["embedded_fonts", "no"]]


def write_symlib(path, symbols):
    root = ["kicad_symbol_lib", ["version", 20251024], ["generator", Q("kicad_symbol_editor")],
            ["generator_version", Q("10.0")]] + list(symbols)
    with open(path, "w") as f:
        f.write(dump(root) + "\n")
