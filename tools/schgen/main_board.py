#!/usr/bin/env python3
"""Generate the main-board schematics (hardware/main-board/*.kicad_sch).

One-shot bootstrap: run once, then edit in KiCad. Re-running overwrites the sheets.
Usage: python3 tools/schgen/main_board.py [--lookup]   (--lookup fills missing LCSC numbers)
"""
import csv, math, os, sys

sys.path.insert(0, os.path.dirname(__file__))
from common import Board, Grid, REPO  # noqa: E402
import verify  # noqa: E402

HW = os.path.join(REPO, "hardware", "main-board")

# Nets that cross sheets (global labels). Power nets (+24V, +3V3, +3.3VA, GND) are power symbols.
GLOBAL = {
    "FE", "V24_SENSE", "NRST", "BOOT0",
    "ETH_REF_CLK", "ETH_MDIO", "ETH_MDC", "ETH_CRS_DV", "ETH_RXD0", "ETH_RXD1", "ETH_TX_EN", "ETH_TXD0",
    "ETH_TXD1", "PHY_NRST",
    "QSPI_CLK", "QSPI_NCS", "QSPI_IO0", "QSPI_IO1", "QSPI_IO2", "QSPI_IO3",
    "RS485_TX", "RS485_RX", "RS485_DE", "DBG_TX", "DBG_RX", "SWDIO", "SWCLK", "SWO",
    "USB_DM", "USB_DP", "USB_VBUS_SENSE", "LED_SCK", "LED_MOSI", "LED_LATCH", "LED_OE", "LED_HEARTBEAT",
    "DO_DIAG_EN",
} | {f"DI{i}" for i in range(1, 17)} | {f"DO{i}" for i in range(1, 17)} \
  | {f"SW_GRP{i}_SENSE" for i in range(1, 5)} | {f"DO_FAULT{i}" for i in range(1, 5)}


# =====================================================================================
def power(b):
    s = b.sheet("power.kicad_sch", 100)
    s.text("24 VDC INPUT, PROTECTION, 3V3 BUCK  -  see docs/PLAN.md 3.1", (20, 15), 2.5)

    # --- input terminal (bottom edge, guard 1): +24V, +24V, 0V, 0V, FE
    j = s.part("Connector:Screw_Terminal_01x05", "J", "PWR 24V", (30, 60), mirror="y",
               footprint="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-5-5.08_1x05_P5.08mm_Horizontal",
               mpn="KF128-5.08-3P + KF128-5.08-2P (hand solder)")
    # bottom edge, footprint rotated 180 deg: pin 5 is leftmost -> reads +24V +24V 0V 0V FE from the front
    s.pins(j, {"5": "24V_IN", "4": "24V_IN", "3": "GND", "2": "GND", "1": "FE"})
    s.flag(j, "2")
    s.flag(j, "1")
    s.text("Bottom edge, guard 1: +24V, +24V, 0V, 0V, FE", (20, 45))

    g = Grid(55, 50, dx=15.24, dy=25.4, cols=6)
    s.two("Device:D_TVS", "D", "SMBJ33CA", g(), "24V_IN", "GND", "Diode_SMD:D_SMB", "C726874", "SMBJ33CA", p1="1", p2="2")
    s.two("Device:Polyfuse", "F", "2A hold", g(), "24V_IN", "24V_F", "Fuse:Fuse_1210_3225Metric", "C20808",
          "SMD1210P200TF")
    d = s.two("Device:D_Schottky", "D", "SS210", g(), "+24V", "24V_F", "Diode_SMD:D_SMA", "C14996", "SS210",
              p1="1", p2="2")  # K=1 -> +24V, A=2 -> 24V_F : reverse-polarity diode
    s.flag(d, "1")
    s.two("Device:C_Polarized", "C", "47u 50V", g(), "+24V", "GND", "Capacitor_THT:CP_Radial_D6.3mm_P2.50mm",
          "C106665", "ERS1HM470E110T")
    s.C("2u2", g(), "+24V", "GND", volt=50, pkg="1210")
    s.C("100n", g(), "+24V", "GND", volt=50)
    g.newrow()
    # FE coupling to 0V (RC), chassis bonding
    s.C("1n", g(), "FE", "GND", volt=2000, pkg="1206")
    s.R("1M", g(), "FE", "GND", pkg="1206", tol="5%")
    # 24 V sense -> ADC (100k/10k: 36 V -> 3.27 V)
    s.R("100k", g(), "+24V", "V24_SENSE")
    s.R("10k", g(), "V24_SENSE", "GND")
    s.C("100n", g(), "V24_SENSE", "GND", volt=16)
    s.text("FE: 1n/2kV || 1M to 0V.  V24_SENSE = 24V x 10/110 -> PA4", (55, 98))

    # --- TPS54360B buck, 24 V -> 3.3 V, fsw ~400 kHz (TI SNVSB93 section 8.2.2)
    vin_max, vout, iout, fsw = 30.0, 3.3, 1.5, 400e3
    rt = 101756 * (fsw / 1e3) ** -1.008                   # kOhm -> 239 k
    cout = 60e-6                                          # 2x47u derated
    fp = iout / (2 * math.pi * vout * cout)
    fco = min(math.sqrt(fp * 1 / (2 * math.pi * 2.5e-3 * cout)), math.sqrt(fp * fsw / 2))
    r_comp = (2 * math.pi * fco * cout / 12) * (vout / (0.8 * 350e-6))
    c_comp = 1 / (2 * math.pi * r_comp * fp)
    c_pole = max(cout * 2.5e-3 / r_comp, 1 / (r_comp * fsw * math.pi))
    calc = (f"Design (TI eq. 44-51): RT={rt:.0f}k  fp={fp:.0f}Hz  fco={fco/1e3:.1f}kHz  "
            f"Rcomp={r_comp/1e3:.2f}k  Ccomp={c_comp*1e9:.1f}n  Cpole={c_pole*1e12:.0f}p")
    s.text("TPS54360B 24V -> 3V3, ~400 kHz.  UVLO: start 16.2 V, stop 14.3 V (560k / 43k).  FB 47k/15k -> 3.307 V.  RT 240k -> 404 kHz\n" + calc,
           (150, 15), 1.8)
    u = s.part("Regulator_Switching:TPS54360DDA", "U", "TPS54360BDDAR", (200, 70), lcsc="C524806",
               mpn="TPS54360BDDAR")
    s.pins(u, {"VIN": "+24V", "EN": "BUCK_EN", "RT/CLK": "BUCK_RT", "BOOT": "BUCK_BOOT", "SW": "BUCK_SW",
               "COMP": "BUCK_COMP", "FB": "BUCK_FB", "GND": "GND", "GNDPAD": "GND"})
    g = Grid(150, 110, dx=15.24, dy=25.4, cols=8)
    s.C("2u2", g(), "+24V", "GND", volt=50, pkg="1210")
    s.C("2u2", g(), "+24V", "GND", volt=50, pkg="1210")
    s.C("100n", g(), "+24V", "GND", volt=50)
    s.R("560k", g(), "+24V", "BUCK_EN")
    s.R("43k", g(), "BUCK_EN", "GND")
    s.R("240k", g(), "BUCK_RT", "GND")
    s.C("100n", g(), "BUCK_BOOT", "BUCK_SW", volt=25)
    s.two("Device:D_Schottky", "D", "SS210", g(), "BUCK_SW", "GND", "Diode_SMD:D_SMA", "C14996", "SS210")
    g.newrow()
    s.two("Device:L", "L", "22u", g(), "BUCK_SW", "+3V3", "Inductor_SMD:L_Bourns_SRN6045TA", "",
          "SRN6045TA-220M (22uH, Isat>=2A, shielded)")
    s.R("5.6k", g(), "BUCK_COMP", "BUCK_COMP_RC")
    s.C("22n", g(), "BUCK_COMP_RC", "GND", volt=25)
    s.C("150p", g(), "BUCK_COMP", "GND", volt=50)
    s.R("47k", g(), "+3V3", "BUCK_FB")
    s.R("15k", g(), "BUCK_FB", "GND")
    c = s.C("47u", g(), "+3V3", "GND", volt=10, pkg="1206")
    s.flag(c, "1")
    s.C("47u", g(), "+3V3", "GND", volt=10, pkg="1206")
    g.newrow()
    s.C("100n", g(), "+3V3", "GND", volt=16)
    # analog 3V3 for MCU VDDA/VREF+
    fb = s.two("Device:FerriteBead", "FB", "600R@100MHz", g(), "+3V3", "+3.3VA", "Inductor_SMD:L_0603_1608Metric",
               "C1002", "GZ1608D601TF")
    s.flag(fb, "2")
    s.C("1u", g(), "+3.3VA", "GND", volt=16)
    s.C("100n", g(), "+3.3VA", "GND", volt=16)
    s.text("+3.3VA (ferrite) feeds MCU VDDA / VREF+", (150, 190))
    return s


# =====================================================================================
def mcu(b):
    s = b.sheet("mcu.kicad_sch", 200)
    s.text("STM32H563VGT6 - pin assignment from firmware/pinout.csv (checked by tools/check_pinout.py)",
           (20, 15), 2.5)
    u = s.part("MCU_ST_STM32H5:STM32H563VGTx", "U", "STM32H563VGT6", (180, 150), lcsc="C18221950",
               mpn="STM32H563VGT6")
    local = {"HSE_IN", "HSE_OUT", "LSE_IN", "LSE_OUT"}
    used = set()
    for row in csv.DictReader(open(os.path.join(REPO, "firmware", "pinout.csv"))):
        net = row["signal"]
        assert net in GLOBAL or net in local, f"pinout signal {net} not declared"
        s.conn(u, row["pin_name"], net)
        used.add(row["pin_name"])
    gpio = {p.name.split("(")[0] for p in u.sdef.pins if p.name[:2] in ("PA", "PB", "PC", "PD", "PE", "PH")}
    for pin in sorted(gpio - used):
        s.conn(u, pin, None)                       # spare GPIO: no-connect
    s.text("Spare GPIO: " + ", ".join(sorted(gpio - used)), (130, 262))
    s.pins(u, {"VDD": "+3V3", "VSS": "GND", "VDDUSB": "+3V3", "VBAT": "+3V3", "VDDA": "+3.3VA",
               "VREF+": "+3.3VA", "VREF-": "GND", "VSSA": "GND", "48": "VCAP1", "98": "VCAP2", "NRST": "NRST",
               "BOOT0": "BOOT0"})

    g = Grid(260, 40, dx=12.7, dy=25.4, cols=10)
    for _ in range(5):
        s.C("100n", g(), "+3V3", "GND", volt=16)              # one per VDD pin
    s.C("4u7", g(), "+3V3", "GND", volt=16, pkg="0805")
    s.C("100n", g(), "+3V3", "GND", volt=16)                 # VDDUSB
    s.C("100n", g(), "+3V3", "GND", volt=16)                 # VBAT
    g.newrow()
    s.C("100n", g(), "+3.3VA", "GND", volt=16)               # VDDA
    s.C("1u", g(), "+3.3VA", "GND", volt=16)                 # VREF+
    s.C("100n", g(), "+3.3VA", "GND", volt=16)
    s.C("2u2", g(), "VCAP1", "GND", volt=16)                 # VCAP pin 48
    s.C("2u2", g(), "VCAP2", "GND", volt=16)                 # VCAP pin 98
    s.C("100n", g(), "NRST", "GND", volt=16)
    s.R("10k", g(), "BOOT0", "GND")
    s.text("VCAP: 2 x 2.2 uF low-ESR (check DS14258 'VCAP' for the LDO configuration)\n"
           "NRST: 100 nF; BOOT0: 10k pull-down, BOOT button on front board", (260, 95))
    g.newrow(); g.newrow()
    # HSE 25 MHz, LSE 32.768 kHz
    y = s.part("Device:Crystal_GND24", "Y", "25MHz", g(), footprint="Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
               lcsc="C5444544", mpn="XL2EL89COI-111YLC-25M")
    s.pins(y, {"1": "HSE_IN", "3": "HSE_OUT", "G": "GND"})
    s.C("15p", g(), "HSE_IN", "GND", volt=50)
    s.C("15p", g(), "HSE_OUT", "GND", volt=50)
    g.skip()
    y = s.part("Device:Crystal", "Y", "32.768kHz", g(), footprint="Crystal:Crystal_SMD_3215-2Pin_3.2x1.5mm",
               lcsc="C2848222", mpn="FC31M2-32.768-N09LLDT")
    s.pins(y, {"1": "LSE_IN", "2": "LSE_OUT"})
    s.C("12p", g(), "LSE_IN", "GND", volt=50)
    s.C("12p", g(), "LSE_OUT", "GND", volt=50)
    s.text("Load caps assume CL = 12 pF (HSE) / 9 pF (LSE) - confirm against crystal datasheets", (260, 175))
    return s


# =====================================================================================
def flash(b):
    s = b.sheet("flash.kicad_sch", 400)
    s.text("W25Q128JV 16 MB data-log flash on OCTOSPI1 (quad)", (20, 15), 2.5)
    u = s.part("Memory_Flash:W25Q128JVS", "U", "W25Q128JVSIQ", (120, 100), lcsc="C97521", mpn="W25Q128JVSIQ")
    s.pins(u, {"~{CS}": "QSPI_NCS", "DO/IO_{1}": "QSPI_IO1", "~{WP}/IO_{2}": "QSPI_IO2",
               "DI/IO_{0}": "QSPI_IO0", "CLK": "FLASH_CLK", "~{HOLD}/~{RESET}/IO_{3}": "QSPI_IO3",
               "VCC": "+3V3", "GND": "GND"})
    g = Grid(180, 70, dx=12.7, dy=25.4, cols=6)
    s.R("22", g(), "QSPI_CLK", "FLASH_CLK")
    s.R("10k", g(), "+3V3", "QSPI_NCS")
    s.R("10k", g(), "+3V3", "QSPI_IO2")
    s.R("10k", g(), "+3V3", "QSPI_IO3")
    s.C("100n", g(), "+3V3", "GND", volt=16)
    s.C("1u", g(), "+3V3", "GND", volt=16)
    s.text("22R series on CLK at the MCU side; pull-ups keep /CS, /WP, /HOLD inactive during reset", (180, 125))
    return s


# =====================================================================================
def ethernet(b):
    s = b.sheet("ethernet.kicad_sch", 300)
    s.text("10/100 Ethernet: LAN8742A (REF_CLK out mode) + HR911105A MagJack", (20, 15), 2.5)
    u = s.part("Interface_Ethernet:LAN8742A", "U", "LAN8742A-CZ-TR", (110, 110), lcsc="C621424",
               mpn="LAN8742A-CZ-TR")
    s.pins(u, {"VDD2A": "3V3_PHY", "VDD1A": "3V3_PHY", "VDDIO": "+3V3", "VDDCR": "PHY_VDDCR", "VSS": "GND",
               "LED2/~{INTSEL}": "PHY_LED2", "LED1/REGOFF": "PHY_LED1",
               "XTAL1/CLKIN": "PHY_XI", "XTAL2": "PHY_XO", "RBIAS": "PHY_RBIAS",
               "RXD1/MODE1": "ETH_RXD1", "RXD0/MODE0": "ETH_RXD0", "CRS_DV/MODE2": "ETH_CRS_DV",
               "RXER/PHYAD0": "PHY_RXER", "MDIO": "ETH_MDIO", "MDC": "ETH_MDC",
               "~{INT}/REFCLKO": "PHY_REFCLKO", "~{RST}": "PHY_NRST",
               "TXEN": "ETH_TX_EN", "TXD0": "ETH_TXD0", "TXD1": "ETH_TXD1",
               "TXP": "MDI_TXP", "TXN": "MDI_TXN", "RXP": "MDI_RXP", "RXN": "MDI_RXN"})
    j = s.part("Connector:RJ45_Hanrun_HR911105A_Horizontal", "J", "HR911105A", (300, 110),
               mpn="HR911105A (HanRun) - verify LCSC; fits CNMB/3/TGRJ45 opening")
    s.pins(j, {"TD+": "MDI_TXP", "TD-": "MDI_TXN", "RD+": "MDI_RXP", "RD-": "MDI_RXN",
               "TCT": "3V3_PHY", "RCT": "3V3_PHY", "8": "FE", "SH": "FE",
               "12": "RJ_LEDY_A", "11": "GND", "9": "RJ_LEDG_A", "10": "GND"})
    s.text("RJ45 LEDs: green (9/10) = LED1 link/activity, yellow (12/11) = LED2 speed. Both active-high\n"
           "because the straps are pulled low (REGOFF=0: internal 1.2 V reg on; nINTSEL=0: REF_CLK out)",
           (230, 80))
    g = Grid(170, 160, dx=12.7, dy=25.4, cols=16)
    fb = s.two("Device:FerriteBead", "FB", "600R@100MHz", g(), "+3V3", "3V3_PHY", "Inductor_SMD:L_0603_1608Metric",
               "C1002", "GZ1608D601TF")
    s.flag(fb, "2")
    s.C("10u", g(), "3V3_PHY", "GND", volt=16, pkg="0805")
    s.C("100n", g(), "3V3_PHY", "GND", volt=16)     # VDD1A
    s.C("100n", g(), "3V3_PHY", "GND", volt=16)     # VDD2A
    s.C("100n", g(), "3V3_PHY", "GND", volt=16)     # TCT/RCT
    s.C("100n", g(), "+3V3", "GND", volt=16)        # VDDIO
    c = s.C("1u", g(), "PHY_VDDCR", "GND", volt=16)
    s.flag(c, "1")                                   # driven by the PHY's internal 1.2 V regulator
    s.C("470p", g(), "PHY_VDDCR", "GND", volt=50)
    s.R("12.1k", g(), "PHY_RBIAS", "GND")
    for n in ("MDI_TXP", "MDI_TXN", "MDI_RXP", "MDI_RXN"):
        s.R("49.9", g(), "3V3_PHY", n)
    g.newrow()
    s.R("10k", g(), "PHY_LED1", "GND")              # REGOFF strap = 0
    s.R("10k", g(), "PHY_LED2", "GND")              # nINTSEL strap = 0 -> REF_CLK out
    s.R("330", g(), "PHY_LED1", "RJ_LEDG_A")
    s.R("330", g(), "PHY_LED2", "RJ_LEDY_A")
    s.R("10k", g(), "PHY_RXER", "GND")              # PHYAD0 = 0
    s.R("1.5k", g(), "+3V3", "ETH_MDIO")
    s.R("10k", g(), "+3V3", "PHY_NRST")
    s.R("22", g(), "PHY_REFCLKO", "ETH_REF_CLK")
    y = s.part("Device:Crystal_GND24", "Y", "25MHz", g(), footprint="Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
               lcsc="C5444544", mpn="XL2EL89COI-111YLC-25M")
    s.pins(y, {"1": "PHY_XI", "3": "PHY_XO", "G": "GND"})
    s.C("15p", g(), "PHY_XI", "GND", volt=50)
    s.C("15p", g(), "PHY_XO", "GND", volt=50)
    s.text("Per LAN8742A DS 3.9.4: 49.9R pull-ups on TXP/TXN/RXP/RXN and magnetics centre taps to the\n"
           "ferrite-filtered 3.3 V. MODE[2:0] internal pull-ups = all capable, auto-neg. PHY address 0.\n"
           "Route MDI pairs 100R differential, keep 50 MHz REF_CLK short (22R source termination).",
           (170, 220))
    return s


# =====================================================================================
def inputs(b):
    s = b.sheet("inputs.kicad_sch", 500)
    s.text("16 x 24 V digital inputs (micro-switches, 5-10 m cables). Closed switch -> LED on -> DIn LOW.",
           (15, 12), 2.5)
    s.text("Per channel: SMF30A TVS, 4k7, BZT52C10 (threshold ~13 V, ~2.7 mA @ 24 V), TLP291-4, 1N4148W reverse "
           "clamp, 10k pull-up + 1 nF", (15, 19), 1.8)
    # terminals + group supplies
    for grp in range(4):
        x = 20 + grp * 100
        j = s.part("Connector:Screw_Terminal_01x08", "J", f"IN{grp*4+1}-{grp*4+4}", (x, 45), mirror="y",
                   footprint="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-8-5.08_1x08_P5.08mm_Horizontal",
                   mpn="KF128-5.08 3P+3P+2P (hand solder)")
        sw = f"24V_SW{grp+1}"
        for k in range(4):
            s.conn(j, str(2 * k + 1), f"IN{grp*4+k+1}")
            s.conn(j, str(2 * k + 2), sw)
        gg = Grid(x + 25, 35, dx=12.7, dy=25.4, cols=5)
        s.two("Device:Polyfuse", "F", "50mA hold", gg(), "+24V", sw, "Fuse:Fuse_1206_3216Metric", "C20797",
              "SMD1206P005TF")
        s.R("100k", gg(), sw, f"SW_GRP{grp+1}_SENSE")
        s.R("10k", gg(), f"SW_GRP{grp+1}_SENSE", "GND")
        s.C("100n", gg(), f"SW_GRP{grp+1}_SENSE", "GND", volt=16)
    # 16 channels
    for i in range(16):
        n = i + 1
        x = 18 + i * 24.13
        col = Grid(x, 85, dx=0, dy=24.13, cols=1)
        s.two("Device:D_TVS", "D", "SMF30A", col(), f"IN{n}", "GND", "Diode_SMD:D_SOD-123F", "C5220706", "SMF30A")
        s.R("4k7", col(), f"IN{n}", f"IN{n}_R", pkg="0805")
        s.two("Device:D_Zener", "D", "BZT52C10", col(), f"IN{n}_R", f"IN{n}_LED", "Diode_SMD:D_SOD-123",
              "C173431", "BZT52C10", rot=90)
        s.two("Device:D", "D", "1N4148W", col(), f"IN{n}_LED", "GND", "Diode_SMD:D_SOD-123", "C81598", "1N4148W",
              rot=90)
        ux, uy = col()
        o = s.part("Isolator:TLP291-4", "U", "TLP291-4", (ux, uy + 3), unit=i % 4 + 1,
                   ref=f"U{501 + i // 4}", lcsc="C60900", mpn="TLP291-4(GB-TP,E)")
        a, k, c, e = {1: ("1", "2", "16", "15"), 2: ("3", "4", "14", "13"),
                      3: ("5", "6", "12", "11"), 4: ("7", "8", "10", "9")}[i % 4 + 1]
        s.pins(o, {a: f"IN{n}_LED", k: "GND", c: f"DI{n}", e: "GND"})
        s.R("10k", col(), "+3V3", f"DI{n}")
        s.C("1n", col(), f"DI{n}", "GND", volt=50)
    return s


# =====================================================================================
def outputs(b):
    s = b.sheet("outputs.kicad_sch", 600)
    s.text("16 x 24 V high-side outputs to external DIN coupling relays (coil < 50 mA). No mains on this board.",
           (15, 12), 2.5)
    s.text("TPS274160A: R_CL = 0.8 V x 2500 / I_lim -> 3.9k = 510 mA per channel. THER = GND -> auto-retry. "
           "ST1-4 wire-OR per chip -> DO_FAULTn (low = fault).\n"
           "B5819W freewheel per output protects against loss of supply with a charged coil (TI DS 8.3.7.3).",
           (15, 19), 1.8)
    for chip in range(4):
        x0 = 30 + chip * 97
        u = s.part("office-io:TPS274160A", "U", "TPS274160ARLHR", (x0 + 20, 75), lcsc="C2873565",
                   mpn="TPS274160ARLHR")
        ch = [chip * 4 + k + 1 for k in range(4)]
        s.pins(u, {"EN1": f"DO{ch[0]}", "EN2": f"DO{ch[1]}", "EN3": f"DO{ch[2]}", "EN4": f"DO{ch[3]}",
                   "DIAG_EN": "DO_DIAG_EN", "THER": "GND", "CL": f"DO_CL{chip+1}",
                   "OUT1": f"OUT{ch[0]}", "OUT2": f"OUT{ch[1]}", "OUT3": f"OUT{ch[2]}", "OUT4": f"OUT{ch[3]}",
                   "ST1": f"DO_FAULT{chip+1}", "ST2": f"DO_FAULT{chip+1}", "ST3": f"DO_FAULT{chip+1}",
                   "ST4": f"DO_FAULT{chip+1}", "VS": "+24V", "GND": "GND", "EP": "GND"})
        g = Grid(x0, 115, dx=12.7, dy=25.4, cols=7)
        s.R("3.9k", g(), f"DO_CL{chip+1}", "GND")
        s.R("10k", g(), "+3V3", f"DO_FAULT{chip+1}")
        s.C("100n", g(), "+24V", "GND", volt=50)
        s.C("2u2", g(), "+24V", "GND", volt=50, pkg="1210")
        g.newrow()
        for c in ch:
            s.two("Device:D_Schottky", "D", "B5819W", g(), f"OUT{c}", "GND", "Diode_SMD:D_SOD-123", "C8598",
                  "B5819W SL", rot=90)
        g.newrow()
        for c in ch:
            s.C("22n", g(), f"OUT{c}", "GND", volt=50)
    for k, (first, ref_y) in enumerate(((1, 230), (9, 230))):
        j = s.part("Connector:Screw_Terminal_01x09", "J", f"OUT{first}-{first+7}", (60 + k * 150, ref_y),
                   mirror="y",
                   footprint="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-9-5.08_1x09_P5.08mm_Horizontal",
                   mpn="KF128-5.08 3P+3P+3P (hand solder)")
        # rotated 180 on the bottom edge: pin 9 is leftmost -> reads OUTn..OUTn+7, 0V from the front
        for k in range(2, 10):
            s.conn(j, str(k), f"OUT{first + 9 - k}")
        s.conn(j, "1", "GND")
    s.text("Bottom edge: guard 2 = OUT1-8 + 0V, guard 3 = OUT9-16 + 0V (relay A2 commons)", (40, 205))
    return s


# =====================================================================================
def comms(b):
    s = b.sheet("comms.kicad_sch", 700)
    s.text("RS-485 Modbus RTU slave. NO termination on board (terminated externally).", (20, 15), 2.5)
    u = s.part("Interface_UART:SP3485EN", "U", "SP3485EN-L/TR", (120, 90), lcsc="C8963", mpn="SP3485EN-L/TR")
    s.pins(u, {"RO": "RS485_RX", "~{RE}": "RS485_DE", "DE": "RS485_DE", "DI": "RS485_TX",
               "A": "RS485_A", "B": "RS485_B", "VCC": "+3V3", "GND": "GND"})
    t = s.part("Diode:SM712_SOT23", "D", "SM712", (200, 90), mpn="SM712 (Semtech/equiv.) - verify LCSC")
    s.pins(t, {"A1": "RS485_A", "A2": "RS485_B", "common": "GND"})
    j = s.part("Connector:Screw_Terminal_01x04", "J", "RS-485", (260, 90), mirror="y",
               footprint="TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-4-5.08_1x04_P5.08mm_Horizontal",
               mpn="KF128-5.08 2P+2P (hand solder)")
    s.pins(j, {"4": "RS485_A", "3": "RS485_B", "2": "GND", "1": "FE"})   # rotated 180: reads A B 0V SHLD
    g = Grid(120, 130, dx=12.7, dy=25.4, cols=6)
    s.C("100n", g(), "+3V3", "GND", volt=16)
    s.R("10k", g(), "RS485_RX", "+3V3")
    s.R("680", g(), "+3V3", "RS485_A", dnp=True)
    s.R("680", g(), "RS485_B", "GND", dnp=True)
    s.text("680R fail-safe bias: DNP by default (bias normally at the master). Populate if the bus has no bias.\n"
           "Terminal: A, B, 0V, SHLD(FE). Bottom edge, guard 1 next to the 24 V input.", (120, 160))
    return s


# =====================================================================================
def debug_ui(b):
    s = b.sheet("debug_ui.kicad_sch", 800)
    s.text("Front-board link, SWD, debug UART, status LEDs", (20, 15), 2.5)
    j = s.part("Connector_Generic:Conn_02x08_Odd_Even", "J", "FRONT LINK", (80, 90),
               footprint="Connector_IDC:IDC-Header_2x08_P2.54mm_Vertical", mpn="2x8 IDC box header 2.54 mm")
    s.pins(j, {"1": "+3V3", "2": "GND", "3": "LED_SCK", "4": "GND", "5": "LED_MOSI", "6": "LED_LATCH",
               "7": "LED_OE", "8": "GND", "9": "USB_DP", "10": "USB_DM", "11": "GND", "12": "USB_VBUS",
               "13": "NRST", "14": "BOOT0", "15": "+3V3", "16": "GND"})
    s.text("Pin-out must match the front board (hardware/front-board, J1)", (55, 60))
    g = Grid(150, 70, dx=12.7, dy=25.4, cols=6)
    s.R("22k", g(), "USB_VBUS", "USB_VBUS_SENSE")
    s.R("33k", g(), "USB_VBUS_SENSE", "GND")
    s.C("100n", g(), "USB_VBUS_SENSE", "GND", volt=16)
    s.text("VBUS 5 V -> 3.0 V sense (USB is data only)", (150, 110))
    d = s.part("Connector:Conn_ARM_JTAG_SWD_10", "J", "SWD", (110, 190),
               footprint="Connector_PinHeader_1.27mm:PinHeader_2x05_P1.27mm_Vertical_SMD",
               mpn="2x5 1.27 mm header (Cortex debug)")
    s.pins(d, {"VTref": "+3V3", "SWDIO/TMS": "SWDIO", "SWCLK/TCK": "SWCLK", "SWO/TDO": "SWO",
               "NC/TDI": None, "GNDDetect": "GND", "~{RESET}": "NRST", "GND": "GND"})
    u = s.part("Connector_Generic:Conn_01x03", "J", "DBG UART", (200, 190),
               footprint="Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical", mpn="1x3 pin header")
    s.pins(u, {"1": "DBG_TX", "2": "DBG_RX", "3": "GND"})
    g = Grid(250, 170, dx=12.7, dy=25.4, cols=6)
    s.R("1k", g(), "LED_HEARTBEAT", "HB_LED_A")
    s.two("Device:LED", "D", "green", g(), "GND", "HB_LED_A", "LED_SMD:LED_0603_1608Metric", "C12624", "KT-0603G")
    s.R("1k", g(), "+3V3", "PWR_LED_A")
    s.two("Device:LED", "D", "green", g(), "GND", "PWR_LED_A", "LED_SMD:LED_0603_1608Metric", "C12624", "KT-0603G")
    s.text("Main-board LEDs: heartbeat (PB13) and 3V3 power - visible with the cover off", (250, 210))
    return s


SHEETS = [power, mcu, flash, ethernet, inputs, outputs, comms, debug_ui]


def main():
    b = Board(HW, "office-io-main", GLOBAL)
    import symbols
    symbols.build()
    for fn in SHEETS:
        fn(b)
    if b.missing:
        if "--lookup" in sys.argv:
            import lcsc
            lcsc.main(sorted(b.missing))
            print("LCSC cache updated - run again")
            return 1
        print("missing LCSC (run with --lookup):", " ".join(sorted(b.missing)))
    for sh in b.sheets:
        sh.write()
    ok = verify.check(b)
    root = os.path.join(HW, "office-io-main.kicad_sch")
    single = verify.single_pin_nets(root)
    fps = verify.missing_footprints(b)
    print(f"single-pin nets: {len(single)}", *single[:40], sep="\n  ")
    print(f"missing footprints: {len(fps)}", *fps, sep="\n  ")
    return 0 if ok and not fps else 2


if __name__ == "__main__":
    sys.exit(main())
