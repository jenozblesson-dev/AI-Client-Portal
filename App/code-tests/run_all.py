"""Runs every code test, several groups at the same time: python code-tests/run_all.py
With names, it runs only those files: python code-tests/run_all.py test_book test_sums"""
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FOLDER = Path(__file__).parent


def groups(file):
    """Each class with tests in it runs by itself. A class that only helps others has no test."""
    words = file.read_text(encoding="utf-8")
    parts = re.split(r"^class (\w+)", words, flags=re.M)[1:]
    return [(file, name) for name, body in zip(parts[::2], parts[1::2]) if "    def test_" in body]


def run(group):
    file, name = group
    done = subprocess.run([sys.executable, str(file), name], capture_output=True, text=True, encoding="utf-8")
    return f"{file.stem} {name}", done.returncode, done.stderr


if __name__ == "__main__":
    files = [FOLDER / f"{name}.py" for name in sys.argv[1:]] or sorted(FOLDER.glob("test_*.py"))
    total, failed = 0, []
    # The groups with pages take longest, so they start first
    work = sorted((group for file in files for group in groups(file)), key=lambda group: "Page" not in group[1])
    with ThreadPoolExecutor(4) as pool:
        for name, code, words in pool.map(run, work):
            code = code or not re.search(r"^Ran \d+ test", words, re.M)  # a file that ends without a test has not passed
            total += int((re.search(r"Ran (\d+) test", words) or [0, 0])[1])
            if code:
                failed.append(name)
                print(f"===== {name}\n{words}")
    print(f"{total} tests in {len(files)} files. " + (f"FAILED: {', '.join(failed)}" if failed else "All passed."))
    sys.exit(bool(failed))
