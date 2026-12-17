#!/usr/bin/env python3
"""Read the iCEBreaker board top's UART report and turn it into measurements.

    python3 syn/board_monitor.py                         # first /dev/cu.usbserial-*1 (FTDI channel B)
    python3 syn/board_monitor.py /dev/cu.usbserial-ib0001 --seconds 60
    python3 syn/board_monitor.py --manifest syn/out/board/pipelined/suite-24.000MHz/manifest.json

Per report line it prints the board's counters plus numbers measured on the
host since the first line (so they get more precise the longer it runs):

  runs/s      how many runs completed per second
  clock       runs/s x the mean clocks per run over the case table (from the
              manifest: mean cycles + 81 for the data load, ending edge and
              gap in icebreaker_top.sv): the core clock the board actually ran
              at, a check on the PLL setting. Needs --manifest.

When a run fails, the board freezes the first failing case and its cycles and
signature (measured / expected) in the report, which this prints. With
--manifest it also names that case's program.
Standard library only (termios), so it runs with the system Python.
At the end (Ctrl-C or --seconds) it prints a one-line verdict.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import termios
import time
from pathlib import Path

LINE = re.compile(r"runs=([0-9A-F]{8}) fails=([0-9A-F]{8}) case=([0-9A-F]{4}) cyc=([0-9A-F]{4})/([0-9A-F]{4}) "
                  r"sig=([0-9A-F]{8})/([0-9A-F]{8}) bad=([0-9A-F]{4}) (PASS|FAIL|WAIT)")


def open_port(path: str, baud: int = 115200) -> int:
    fd = os.open(path, os.O_RDONLY | os.O_NOCTTY)
    attrs = termios.tcgetattr(fd)
    attrs[0] = 0                                        # iflag: raw
    attrs[1] = 0                                        # oflag
    attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    attrs[3] = 0                                        # lflag: no echo, no canonical mode
    speed = getattr(termios, f"B{baud}")
    attrs[4] = attrs[5] = speed
    attrs[6][termios.VMIN] = 1
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    termios.tcflush(fd, termios.TCIFLUSH)
    return fd


def default_port() -> str:
    ports = sorted(glob.glob("/dev/cu.usbserial-*1")) or sorted(glob.glob("/dev/ttyUSB1"))
    if not ports:
        sys.exit("no iCEBreaker UART found (expected /dev/cu.usbserial-*1); is the board plugged in?")
    return ports[0]


def lines(fd: int):
    buf = b""
    while True:
        buf += os.read(fd, 256)
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            yield time.monotonic(), line.decode("ascii", "replace").strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("port", nargs="?")
    ap.add_argument("--manifest", type=Path, help="manifest.json of the flashed build")
    ap.add_argument("--seconds", type=float, default=0, help="stop after this long (default: until Ctrl-C)")
    args = ap.parse_args()

    man = json.loads(args.manifest.read_text()) if args.manifest else None
    port = args.port or default_port()
    fd = open_port(port)
    print(f"reading {port}" + (f"; build: {man['design']} suite ({man['n_cases']} cases) @ {man['clock_mhz']:.3f} MHz"
                               f" (static Fmax {man['static_fmax_mhz']:.1f})" if man else ""))

    def program(case: int) -> str:
        return f" ({man['programs'][case % len(man['programs'])]})" if man else ""

    start, prev, last, bad_lines = time.monotonic(), None, None, 0
    try:
        for t, text in lines(fd):
            m = LINE.fullmatch(text)
            if not m:
                bad_lines += 1
                print(f"  garbled line: {text!r}")
                continue
            runs, fails, case, cyc, ecyc, sig, esig, bad = (int(g, 16) for g in m.groups()[:8])
            status = m.group(9)
            if prev is None or runs < prev[1]:              # first line, new bitstream, or the button
                prev, bad_lines = (t, runs), 0              # cleared the counters: start over
            rate = ""
            if t - prev[0] >= 2 and runs > prev[1]:        # lines buffered before we started arrive at once
                rps = (runs - prev[1]) / (t - prev[0])
                rate = f"  {rps:9.0f} runs/s"
                if man:
                    rate += f"  clock {rps * man['mean_run_clocks'] / 1e6:7.3f} MHz"
            detail = ""
            if bad != 0xFFFF:
                detail = (f"  first failure: case {bad}{program(bad)} cycles {cyc}/{ecyc} "
                          f"sig {sig:08X}/{esig:08X}")
            print(f"runs {runs:10d}  fails {fails:8d}  {status}{rate}{detail}")
            last = (runs, fails, status, bad, cyc, ecyc, sig, esig)
            if args.seconds and t - start >= args.seconds:
                break
    except KeyboardInterrupt:
        pass
    if last:
        runs, fails, status, bad, cyc, ecyc, sig, esig = last
        first = (f"first failing case {bad}{program(bad)}: cycles {cyc} (simulation {ecyc}), "
                 f"sig {sig:08X} (simulation {esig:08X})" if bad != 0xFFFF else "no failing case")
        print(f"\nverdict: {status}: {runs} runs, {fails} failed, {bad_lines} garbled lines; {first}")
        return 0 if status == "PASS" and bad_lines == 0 else 1
    print("no report received")
    return 1


if __name__ == "__main__":
    sys.exit(main())
