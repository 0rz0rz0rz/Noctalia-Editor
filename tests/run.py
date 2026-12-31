#!/usr/bin/env python3
"""Run all tests, each class in a process of its own and as many at the same time as the PC has room for.

python3 tests/run.py [part of a file or class name …]
"""

import concurrent.futures
import os
import re
import subprocess
import sys
import time
from pathlib import Path


def classes():
    """[(file, class)] of every class that has tests itself."""
    for file in sorted(Path(__file__).parent.glob("test_*.py")):
        for name, body in re.findall(r"^class (\w+)\(.*?\):\n((?:[ \t].*\n|\n)*)", file.read_text(encoding="utf-8"), re.M):
            if re.search(r"^    def test_", body, re.M):
                yield file, name


def run(entry):
    file, name = entry
    start = time.monotonic()
    done = subprocess.run([sys.executable, str(file), name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    return file, name, done.returncode, done.stdout, time.monotonic() - start


wanted = [entry for entry in classes() if not sys.argv[1:] or any(part in f"{entry[0].name} {entry[1]}" for part in sys.argv[1:])]
failed = not wanted
with concurrent.futures.ThreadPoolExecutor(max(2, min(8, (os.cpu_count() or 4) // 2))) as pool:
    for file, name, code, output, seconds in pool.map(run, wanted):
        failed = failed or code != 0
        count = re.search(r"^Ran (\d+) test", output, re.M)
        print(f"{'ok    ' if code == 0 else 'FAILED'} {file.name} {name}: {count.group(1) if count else 'no'} tests, {seconds:.1f} s", flush=True)
        if code or "skipped" in output:
            print(output)
sys.exit(1 if failed else 0)
