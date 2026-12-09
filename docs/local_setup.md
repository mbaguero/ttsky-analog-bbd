# Local setup and simulation

These steps run on your own machine (macOS, Linux or WSL). Everything reads
`PDK_ROOT`, so the same commands work wherever your PDK lives.

## 1. Tools

| Tool    | macOS (Homebrew)          | Ubuntu / WSL                 | Needed for            |
|---------|---------------------------|------------------------------|-----------------------|
| ngspice | `brew install ngspice`    | `sudo apt install ngspice`   | simulation            |
| ciel    | `pip install ciel`        | `pip install ciel`           | PDK install           |
| xschem  | build from source or IIC-OSIC-TOOLS | `sudo apt install xschem` | schematics (optional now) |
| magic   | `brew install magic` (or IIC-OSIC-TOOLS) | `sudo apt install magic` | layout, GDS/LEF export |
| KLayout | already installed         | already installed            | layout viewing, DRC   |

Check with `ngspice --version`, `ciel --version` and `magic --version`.

## 2. PDK

Tiny Tapeout's precheck for sky130 uses this open_pdks version:

```sh
export PDK_ROOT=~/.ciel            # wherever your .ciel folder is
export PDK=sky130A
ciel enable --pdk-family sky130 0536d02d875c8f67dd7cca3902ac457e62f20005
ls $PDK_ROOT/sky130A/libs.tech/ngspice/sky130.lib.spice   # must exist
```

Put the two `export` lines in your shell profile (`~/.zshrc` or `~/.bashrc`),
so that VS Code terminals pick them up too.

## 3. Single-stage BBD testbench

```sh
python3 sim/run_stage.py                      # sweeps Vin 0.2..2.0 V, tt corner
python3 sim/run_stage.py --vin 0.5 1.5 0.25   # custom sweep
python3 sim/run_stage.py --param wmos=8 --param tper=20u
```

It writes netlists, ngspice logs and `stage_report.txt` to `sim/out/` and
prints:

- **Stage gain and charge-transfer inefficiency** (1 - gain) for N2 -> N3.
- **Offset per stage**, the DC shift that the stage adds.
- **Clock feedthrough onto the reset node**, the step on N1 when phi2 falls.
  Its slope against the signal is the part that turns into distortion.
- **Clock coupling ratio**, dV(N2)/dVclk. The parasitics on the storage node
  pull it below 1.
- **Highest storage-node voltage**. Nodes swing up to about 2*Vclk - Vt
  before transfer, so check this against the 5.5 V gate-oxide limit of
  `nfet_g5v0d10v5`.

To look at waveforms, open one netlist from `sim/out/` in ngspice
interactively and plot it:

```sh
cd sim/out && ngspice stage_vin1.000.spice
ngspice> run
ngspice> plot v(phi1) v(phi2) v(n1) v(n2) v(n3)
```

## 4. Layout starting point

This creates the empty 2x2 3.3V tile with VDPWR, VGND and VAPWR stripes, and
exports `gds/` and `lef/` for the GDS action:

```sh
magic -dnull -noconsole -rcfile $PDK_ROOT/sky130A/libs.tech/magic/sky130A.magicrc mag/init_project.tcl
klayout gds/tt_um_mbaguero_bbd.gds        # look at it
```
