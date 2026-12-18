#!/usr/bin/env python3
"""Validate firmware/pinout.csv against KiCad's STM32H563 symbol (alternate pin functions).

Checks: pin exists on the package, peripheral function is available on that pin,
no pin used twice, no signal used twice, EXTI line numbers unique.
Usage: tools/check_pinout.py [symbol] [csv]
"""
import csv, re, sys, collections, pathlib

SYMLIB = "/usr/share/kicad/symbols/MCU_ST_STM32H5.kicad_sym"
symbol = sys.argv[1] if len(sys.argv) > 1 else "STM32H563VITx"   # VGT6 shares the VITx pinout
path = sys.argv[2] if len(sys.argv) > 2 else str(pathlib.Path(__file__).parent.parent / "firmware/pinout.csv")

lib = open(SYMLIB).read()
start = lib.index(f'(symbol "{symbol}"')
end = lib.find('\n\t(symbol "', start + 10)
block = lib[start:end]
pins = {}
for m in re.finditer(r'\(pin \w+ \w+(.*?)\n\t\t\t\)\n', block, re.S):
    body = m.group(1)
    name = re.search(r'\(name "([^"]+)"', body).group(1).split("(")[0]
    pins[name] = set(re.findall(r'\(alternate "([^"]+)"', body))

GENERIC = re.compile(r"^GPIO_(Input|Output|EXTI\d+|Analog)$")
errors, used_pins, used_sig, exti = [], collections.Counter(), collections.Counter(), {}
rows = list(csv.DictReader(open(path)))
for r in rows:
    p, sig, fn = r["pin_name"], r["signal"], r["function"]
    used_pins[p] += 1; used_sig[sig] += 1
    if p not in pins:
        errors.append(f"{sig}: pin {p} not on {symbol}"); continue
    if not GENERIC.match(fn) and fn not in pins[p]:
        errors.append(f"{sig}: {fn} not available on {p} (has: {' '.join(sorted(pins[p]))})")
    if fn.startswith("GPIO_EXTI"):
        n = int(fn[9:])
        if n != int(re.sub(r"\D", "", p)):
            errors.append(f"{sig}: EXTI{n} does not match pin {p}")
        if n in exti:
            errors.append(f"{sig}: EXTI{n} already used by {exti[n]}")
        exti[n] = sig
errors += [f"pin {p} used {c}x" for p, c in used_pins.items() if c > 1]
errors += [f"signal {s} used {c}x" for s, c in used_sig.items() if c > 1]
gpio = [n for n in pins if re.match(r"^P[A-H]\d+$", n)]
free = sorted(set(gpio) - set(used_pins))
print(f"{len(rows)} signals, {len(used_pins)}/{len(gpio)} GPIO used, free: {' '.join(free) or '-'}")
for e in errors:
    print("ERROR:", e)
sys.exit(1 if errors else 0)
