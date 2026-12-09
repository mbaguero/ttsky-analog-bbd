#!/usr/bin/env python3
"""Run the single-stage BBD testbench over a sweep of input levels and
report charge-transfer loss and clock feedthrough per stage.

Usage:
    python3 sim/run_stage.py                 # default sweep, tt corner
    python3 sim/run_stage.py --vin 0.4 1.8 0.2 --param vclk=3.3 --param tper=10u

PDK location: $PDK_ROOT/sky130A (PDK_ROOT defaults to ~/.ciel, where ciel
installs it). Set PDK=sky130B to use the other variant.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TB = HERE / "bbd_stage_tb.spice"
OUT = HERE / "out"


def pdk_lib() -> Path:
    root = Path(os.environ.get("PDK_ROOT", Path.home() / ".ciel")).expanduser()
    pdk = os.environ.get("PDK", "sky130A")
    lib = root / pdk / "libs.tech" / "ngspice" / "sky130.lib.spice"
    if not lib.is_file():
        sys.exit(f"sky130 ngspice library not found at {lib}\n"
                 "Set PDK_ROOT to the folder that holds sky130A "
                 "(for ciel that is usually ~/.ciel).")
    return lib


def run_one(netlist: str, vin: float, params: dict, workdir: Path) -> dict:
    text = netlist
    for name, value in {"vin": vin, **params}.items():
        text, n = re.subn(rf"^(\.param\s+{name}\s*=\s*)\S+",
                          rf"\g<1>{value}", text, flags=re.M)
        if n == 0:
            sys.exit(f"unknown parameter '{name}'")
    cir = workdir / f"stage_vin{vin:.3f}.spice"
    cir.write_text(text)
    log = workdir / f"stage_vin{vin:.3f}.log"
    res = subprocess.run(["ngspice", "-b", str(cir)], capture_output=True,
                         text=True, cwd=workdir)
    log.write_text(res.stdout + res.stderr)
    meas = {}
    for m in re.finditer(r"^(\w+)\s*=\s*([-+0-9.eE]+)", res.stdout, re.M):
        meas[m.group(1).lower()] = float(m.group(2))
    need = ["v1_s", "v2_s", "v3_s", "v2_h", "v1_r", "v1_rf", "vmax1", "vmax2", "vmax3", "vmin2"]
    missing = [k for k in need if k not in meas]
    if missing:
        sys.exit(f"ngspice run for vin={vin} did not report {missing}; see {log}")
    return meas


def slope(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vin", nargs=3, type=float, default=[0.2, 2.0, 0.2],
                    metavar=("START", "STOP", "STEP"))
    ap.add_argument("--param", action="append", default=[],
                    help="override a testbench .param, e.g. wmos=8")
    args = ap.parse_args()
    if not shutil.which("ngspice"):
        sys.exit("ngspice not found on PATH")

    params = dict(p.split("=", 1) for p in args.param)
    vclk = float(params.get("vclk", 3.3))
    start, stop, step = args.vin
    vins = [round(start + i * step, 6)
            for i in range(int(round((stop - start) / step)) + 1)]

    netlist = TB.read_text().replace("PDK_LIB_PATH", str(pdk_lib()))
    OUT.mkdir(exist_ok=True)
    rows = [(v, run_one(netlist, v, params, OUT)) for v in vins]

    hdr = (f"{'vin':>5} {'N1 sig':>8} {'N2 sig':>8} {'N3 sig':>8} "
           f"{'N3-N2':>8} {'N1 rst':>7} {'rst ft':>8} {'max V':>6} {'min V':>6}")
    lines = [hdr, "-" * len(hdr)]
    for v, m in rows:
        vmax = max(m["vmax1"], m["vmax2"], m["vmax3"])
        lines.append(f"{v:5.2f} {m['v1_s']:8.4f} {m['v2_s']:8.4f} {m['v3_s']:8.4f} "
                     f"{(m['v3_s'] - m['v2_s']) * 1e3:7.2f}m {m['v1_r']:7.4f} "
                     f"{(m['v1_rf'] - m['v1_r']) * 1e3:7.2f}m {vmax:6.3f} {m['vmin2']:6.3f}")

    xs = [v for v, _ in rows]
    v1 = [m["v1_s"] for _, m in rows]
    v2 = [m["v2_s"] for _, m in rows]
    v3 = [m["v3_s"] for _, m in rows]
    gain = slope(v2, v3)
    offs = [b - a for a, b in zip(v2, v3)]
    rst_ft = [m["v1_rf"] - m["v1_r"] for _, m in rows]
    coup = [(m["v2_h"] - m["v2_s"]) / vclk for _, m in rows]
    summary = [
        "",
        f"Stage gain N2->N3 (fit over sweep)    : {gain:.5f}",
        f"Charge-transfer inefficiency (1-gain) : {1 - gain:.2e} per stage",
        f"Offset per stage (N3-N2), range       : {min(offs)*1e3:.2f} .. {max(offs)*1e3:.2f} mV",
        f"Input to first node gain (N1/vin)     : {slope(xs, v1):.5f}",
        f"Linearity: N3 residual from line      : {max(abs(y - (gain*x + (sum(v3)-gain*sum(v2))/len(v2))) for x, y in zip(v2, v3))*1e3:.2f} mV max",
        f"Clock feedthrough onto reset node N1  : {min(rst_ft)*1e3:.2f} .. {max(rst_ft)*1e3:.2f} mV"
        f" when phi2 falls (slope vs signal {slope(v2, rst_ft)*1e3:.2f} mV/V)",
        f"Clock coupling ratio dV(N2)/dVclk     : {min(coup):.4f} .. {max(coup):.4f} (ideal 1)",
        f"Highest storage-node voltage          : {max(max(m['vmax1'], m['vmax2'], m['vmax3']) for _, m in rows):.3f} V",
    ]
    report = "\n".join(lines + summary)
    print(report)
    (OUT / "stage_report.txt").write_text(report + "\n")


if __name__ == "__main__":
    main()
