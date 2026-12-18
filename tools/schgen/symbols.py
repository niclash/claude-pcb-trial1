"""Project symbol library (hardware/lib/office-io.kicad_sym)."""
import os, sys

sys.path.insert(0, os.path.dirname(__file__))
import kisch  # noqa: E402
from common import REPO  # noqa: E402

LIB = os.path.join(REPO, "hardware", "lib", "office-io.kicad_sym")


def tps274160a():
    # TI SLVSF05A Table 6-1, version A (RLH WQFN-28 4x5, EP = pin 29)
    return kisch.make_symbol(
        "TPS274160A",
        left=[("27", "EN1", "input"), ("28", "EN2", "input"), ("1", "EN3", "input"), ("2", "EN4", "input"),
              None, ("11", "DIAG_EN", "input"), ("10", "THER", "input"), None, ("7", "CL", "passive")],
        right=[(("24", "25"), "OUT1", "output"), (("22", "23"), "OUT2", "output"),
               (("14", "15"), "OUT3", "output"), (("12", "13"), "OUT4", "output"), None,
               ("3", "ST1", "open_collector"), ("4", "ST2", "open_collector"),
               ("5", "ST3", "open_collector"), ("6", "ST4", "open_collector")],
        top=[(("17", "18", "19", "20"), "VS", "power_in")],
        bottom=[(("9", "26"), "GND", "power_in"), ("29", "EP", "passive")],
        hidden_nc=("8", "16", "21"),
        footprint="Package_DFN_QFN:VQFN-28-1EP_4x5mm_P0.5mm_EP2.55x3.55mm_ThermalVias",
        datasheet="https://www.ti.com/lit/ds/symlink/tps274160.pdf",
        description="Quad 160 mOhm smart high-side switch, adjustable current limit, per-channel open-drain status (version A)",
    )


def build():
    kisch.write_symlib(LIB, [tps274160a()])


if __name__ == "__main__":
    build()
    print("wrote", LIB)
