#!/usr/bin/env python3
"""Read the iCEBreaker board top's UART report and turn it into measurements.

    python3 syn/board_monitor.py                         # first /dev/cu.usbserial-*1 (FTDI channel B)
    python3 syn/board_monitor.py /dev/cu.usbserial-ib0001 --seconds 60
    python3 syn/board_monitor.py --manifest syn/out/board/pipelined/fwd_loop_test-24.000MHz/manifest.json

Per report line it prints the board's counters plus numbers measured on the
host since the first line (so they get more precise the longer it runs):

  runs/s      how many program runs completed per second
  clock       runs/s x (cycles + 21): the core clock the board actually ran
              at (a run is 4 reset cycles + cycles + 1 ending edge + 16 gap
              cycles in icebreaker_top.sv), a check on the PLL setting
  runtime     cycles / clock: the program's time on the hardware

With --manifest it also checks the board's expected values against the build.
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

LINE = re.compile(r"runs=([0-9A-F]{8}) fails=([0-9A-F]{8}) cyc=([0-9A-F]{8})/([0-9A-F]{8}) "
                  r"sig=([0-9A-F]{8})/([0-9A-F]{8}) (PASS|FAIL|WAIT)")
RUN_OVERHEAD = 21       # cycles per run besides the program: 4 reset + 1 ending edge + 16 gap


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
    print(f"reading {port}" + (f"; build: {man['design']} {man['program']} @ {man['clock_mhz']:.3f} MHz"
                               f" (static Fmax {man['static_fmax_mhz']:.1f})" if man else ""))
    start, prev, last, bad_lines = time.monotonic(), None, None, 0
    try:
        for t, text in lines(fd):
            m = LINE.fullmatch(text)
            if not m:
                bad_lines += 1
                print(f"  garbled line: {text!r}")
                continue
            runs, fails, cyc, ecyc, sig, esig = (int(g, 16) for g in m.groups()[:6])
            status = m.group(7)
            if man and (ecyc, f"{esig:08X}") != (man["expected_cycles"], man["expected_signature"]):
                print("  WARNING: the board's expected values differ from the manifest: wrong bitstream?")
            if prev is None or runs < prev[1]:              # first line, new bitstream, or the button
                prev, bad_lines = (t, runs), 0              # cleared the counters: start over
            rate = ""
            if t - prev[0] >= 2 and runs > prev[1]:        # lines buffered before we started arrive at once
                rps = (runs - prev[1]) / (t - prev[0])
                clk = rps * (cyc + RUN_OVERHEAD) / 1e6
                rate = f"  {rps:9.0f} runs/s  clock {clk:7.3f} MHz  runtime {cyc / clk:8.2f} us"
            print(f"runs {runs:10d}  fails {fails:8d}  cycles {cyc:5d}/{ecyc:<5d} "
                  f"sig {'ok ' if sig == esig else 'BAD'} {status}{rate}")
            last = (runs, fails, cyc, ecyc, status)
            if args.seconds and t - start >= args.seconds:
                break
    except KeyboardInterrupt:
        pass
    if last:
        runs, fails, cyc, ecyc, status = last
        print(f"\nverdict: {status}: {runs} runs, {fails} failed, {bad_lines} garbled lines; "
              f"cycles {cyc} (simulation {ecyc})")
        return 0 if status == "PASS" and bad_lines == 0 else 1
    print("no report received")
    return 1


if __name__ == "__main__":
    sys.exit(main())
