#!/usr/bin/env python3
"""Paired bitstreams for a controlled comparison of board tests.

    .venv/bin/python syn/board_paired.py pipelined-fwd 27.75
    openFPGALoader -b ice40_generic syn/out/board/paired/pipelined-fwd-27.750MHz/control/icebreaker.bin
    python3 syn/board_monitor.py --manifest syn/out/board/paired/pipelined-fwd-27.750MHz/control/manifest.json

Each syn/board.py bitstream is placed and routed on its own, and placements
differ enough between builds (static Fmax moves by 5-10%) that "passes at X
MHz, fails at Y" mixes the test with placement luck. This places and routes
the suite top once, with random placeholder ROM contents (icebram -g), then
writes the ROMs into that one placement with icebram, twice:

    suite/    the real test (syn/board.py: 8 programs, random data per run)
    control/  fwd_loop_test in all 8 slots: the old board test. It writes its
              data before reading it, so every run computes the same thing
              whatever the random data RAM holds.

The two bitstreams differ only in block RAM contents, so a clock where control
passes and suite fails is a failure that only the new test catches.
Outputs (git-ignored): syn/out/board/paired/<design>-<MHz>MHz/{suite,control}/
"""
import json
import subprocess
import sys
from pathlib import Path

SYN = Path(__file__).resolve().parent
sys.path.insert(0, str(SYN))
sys.path.insert(0, str(SYN.parent / "tb"))
import board  # noqa: E402
import pnr  # noqa: E402
from models import load_hex  # noqa: E402

if len(sys.argv) != 3 or sys.argv[1] not in board.synth.DESIGNS:
    sys.exit(__doc__)
design, mhz = sys.argv[1], float(sys.argv[2])
pll = board.pll_config(mhz)
out = board.REPO / "syn/out/board/paired" / f"{design}-{pll['mhz']:.3f}MHz"
suite = board.write_suite(design, out / "suite")
real_programs = board.suite_programs
fwd = load_hex(board.REPO / "tests/hex/fwd_loop_test.mem")
board.suite_programs = lambda: [("fwd_loop_test", fwd)] * board.SLOTS
board.suite_cases.cache_clear()
control = board.write_suite(design, out / "control")
board.suite_programs = real_programs
board.suite_cases.cache_clear()

ph = out / "placeholder"; ph.mkdir(exist_ok=True)
for name, w, d in (("programs.mem", 32, 64 * board.SLOTS), ("expected.mem", 48, board.N_CASES)):
    (ph / name).write_bytes(subprocess.run(["icebram", "-g", "-s", "7", str(w), str(d)], capture_output=True, check=True).stdout)
verilog = out / "icebreaker_top.v"
with verilog.open("w") as f:
    subprocess.run(["sv2v", "-DSYNTHESIS", *(f"-D{x}" for x in board.defines(design)), *map(str, board.sources(design))], stdout=f, check=True)
params = board.top_params(design, {**suite, "programs_file": ph / "programs.mem", "expected_file": ph / "expected.mem"}, pll)
script = "; ".join([f"read_verilog -defer {verilog}", "chparam " + " ".join(f"-set {k} {v}" for k, v in params.items()) + " icebreaker_top",  # one call: each chparam re-elaborates
                    "synth_ice40 -top icebreaker_top", f"write_json {out / 'netlist.json'}"])
subprocess.run(["yosys", "-q", "-l", str(out / "yosys.log"), "-p", script], check=True)
rep = pnr.place_and_route(out / "netlist.json", pnr.BOARD_PCF, out, freq_mhz=pll["mhz"], seed=1)
fmax = pnr.fmax_of(rep, None)
for name, s, progs in (("suite", suite, [n for n, _ in board.suite_programs()]), ("control", control, ["fwd_loop_test"] * 8)):
    d = out / name
    asc = Path(rep["asc"]).read_bytes()
    for f in ("programs.mem", "expected.mem"):
        r = subprocess.run(["icebram", str(ph / f), str(d / f)], input=asc, capture_output=True)
        assert r.returncode == 0, r.stderr.decode()[-400:]
        asc = r.stdout
    (d / "pnr.asc").write_bytes(asc)
    subprocess.run(["icepack", str(d / "pnr.asc"), str(d / "icebreaker.bin")], check=True)
    (d / "manifest.json").write_text(json.dumps({
        "design": design, "program": name, "clock_mhz": pll["mhz"], "programs": progs, "n_cases": s["n_cases"],
        "mean_cycles": s["mean_cycles"], "mean_run_clocks": s["mean_run_clocks"], "max_cycles": s["max_cycles"],
        "static_fmax_mhz": fmax}, indent=2))
print(design, pll["mhz"], f"static Fmax {fmax:.1f}", "->", out)
