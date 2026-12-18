"""Shared helpers for the office-io schematic generators."""
import json, os, re, sys

sys.path.insert(0, os.path.dirname(__file__))
import kisch  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
CACHE = os.path.join(HERE, "lcsc_cache.json")

POWER_NETS = {"+24V", "+3V3", "+3.3VA", "GND", "+5V"}

R_FP = {"0402": "Resistor_SMD:R_0402_1005Metric", "0603": "Resistor_SMD:R_0603_1608Metric",
        "0805": "Resistor_SMD:R_0805_2012Metric", "1206": "Resistor_SMD:R_1206_3216Metric"}
C_FP = {"0402": "Capacitor_SMD:C_0402_1005Metric", "0603": "Capacitor_SMD:C_0603_1608Metric",
        "0805": "Capacitor_SMD:C_0805_2012Metric", "1206": "Capacitor_SMD:C_1206_3216Metric",
        "1210": "Capacitor_SMD:C_1210_3225Metric"}


def parse_value(v):
    """'4k7' -> 4700, '100n' -> 1e-7, '2u2' -> 2.2e-6, '49.9' -> 49.9"""
    mult = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "M": 1e6, "R": 1}
    m = re.match(r"^(\d+)([pnumkMR])(\d*)$", v)
    if m:
        return float(m.group(1) + "." + (m.group(3) or "0")) * mult[m.group(2)]
    m = re.match(r"^([\d.]+)([pnumkMR]?)$", v)
    return float(m.group(1)) * mult.get(m.group(2), 1)


def load_cache():
    return json.load(open(CACHE)) if os.path.exists(CACHE) else {}


class Board:
    """Reads the root schematic for UUIDs and hands out Sheet objects."""

    def __init__(self, hwdir, project, global_nets):
        self.hwdir, self.project = hwdir, project
        self.global_nets = set(global_nets)
        root = kisch.parse(open(os.path.join(hwdir, project + ".kicad_sch")).read())
        self.root_uuid = kisch.find1(root, "uuid")[1]
        self.sheet_uuid = {}
        for sh in kisch.find(root, "sheet"):
            props = {p[1]: p[2] for p in kisch.find(sh, "property")}
            self.sheet_uuid[props["Sheetfile"]] = (kisch.find1(sh, "uuid")[1], props["Sheetname"])
        extra = {"office-io": os.path.join(REPO, "hardware", "lib", "office-io.kicad_sym")}
        self.libs = kisch.Libs(extra)
        self.cache = load_cache()
        self.missing = set()
        self.sheets = []

    def sheet(self, fname, base):
        su, name = self.sheet_uuid[fname]
        path = os.path.join(self.hwdir, fname)
        file_uuid = None
        if os.path.exists(path):
            file_uuid = kisch.find1(kisch.parse(open(path).read()), "uuid")[1]
        s = kisch.Sheet(path, f"{self.project} - {name}", self.project, self.root_uuid, su, self.libs,
                        file_uuid=file_uuid)
        s.name = name
        s.board = self
        s.counters = {}
        s.base = base
        self.sheets.append(s)
        return S(s)


class S:
    """Sheet facade with part helpers and net routing."""

    def __init__(self, sheet):
        self.s = sheet
        self.b = sheet.board

    # ---- references
    def ref(self, prefix):
        n = self.s.counters.get(prefix, self.s.base) + 1
        self.s.counters[prefix] = n
        return f"{prefix}{n}"

    # ---- generic placement
    def part(self, lib_id, prefix, value, at, rot=0, footprint="", lcsc="", mpn="", unit=1, ref=None,
             mirror=None, dnp=False, **extra):
        fields = {}
        if lcsc:
            fields["LCSC"] = lcsc
        if mpn:
            fields["MPN"] = mpn
        fields.update(extra)
        if not footprint:
            footprint = self.b.libs.get(lib_id).props.get("Footprint", "")
        return self.s.add(lib_id, ref or self.ref(prefix), value, at, rot, unit, footprint, fields, mirror, dnp)

    def R(self, value, at, n1, n2, pkg="0603", tol="1%", rot=0, dnp=False):
        key = f"R|{value}|{pkg}"
        lcsc = self.b.cache.get(key, "")
        if not lcsc:
            self.b.missing.add(key)
        r = self.part("Device:R", "R", value, at, rot, R_FP[pkg], lcsc, dnp=dnp, Tolerance=tol)
        self.conn(r, "1", n1); self.conn(r, "2", n2)
        return r

    def C(self, value, at, n1, n2, volt=50, pkg="0603", rot=0, dnp=False):
        key = f"C|{value}|{pkg}|{volt}"
        lcsc = self.b.cache.get(key, "")
        if not lcsc:
            self.b.missing.add(key)
        c = self.part("Device:C", "C", value, at, rot, C_FP[pkg], lcsc, dnp=dnp, Voltage=f"{volt}V")
        self.conn(c, "1", n1); self.conn(c, "2", n2)
        return c

    def two(self, lib_id, prefix, value, at, n1, n2, footprint, lcsc="", mpn="", rot=0, p1="1", p2="2"):
        x = self.part(lib_id, prefix, value, at, rot, footprint, lcsc, mpn)
        self.conn(x, p1, n1); self.conn(x, p2, n2)
        return x

    # ---- nets
    def conn(self, inst, pin, net):
        if net is None:
            self.s.nc(inst, pin)
        elif net in POWER_NETS:
            self.s.power(inst, pin, net)
        elif net in self.b.global_nets:
            self.s.glabel(inst, pin, net)
        else:
            self.s.label(inst, pin, net)

    def pins(self, inst, mapping):
        for pin, net in mapping.items():
            self.conn(inst, pin, net)

    def flag(self, inst, pin):
        self.s.flag(inst, pin)

    def text(self, s, at, size=1.8):
        self.s.text(s, at, size)


class Grid:
    """Simple left-to-right, top-to-bottom placement for small parts."""

    def __init__(self, x0, y0, dx=10.16, dy=22.86, cols=12):
        self.x0, self.y0, self.dx, self.dy, self.cols, self.i = x0, y0, dx, dy, cols, 0

    def __call__(self):
        c, r = self.i % self.cols, self.i // self.cols
        self.i += 1
        return (self.x0 + c * self.dx, self.y0 + r * self.dy)

    def skip(self, n=1):
        self.i += n

    def newrow(self):
        if self.i % self.cols:
            self.i += self.cols - self.i % self.cols
