"""Runs every code test and every fixed check once, and saves the result:

    python code-tests/fixed_checks.py

It needs no AI model: a pretend one stands in for it. The file belongs to exactly this version of the program. After any change in app, data or settings.json it runs again."""
import ast
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from run_all import groups  # noqa: E402
from app import files, practice  # noqa: E402
from app.changes import code_of  # noqa: E402
from app.rules import DATA  # noqa: E402

FOLDER, LONGEST = PROJECT / "code-tests", 15 * 60  # seconds for one group of tests
PASSWORDS = ("test_sign_in",)  # the app's own rules for passwords, with passwords of 12 and more characters
# Checks that need a real browser. They stand in the code tests: {check: (what, the class in test_look.py)}
IN_A_BROWSER = {"PC44": "All client pages with axe-core, with the keyboard only, and with letters twice as large", "PC45": "All client pages at 360, 768 and 1,280 pixels: nothing is cut off"}


def run_group(group):
    """{name of the test: passed}. A group that did not start or did not end counts as failed."""
    file, name = group
    try:
        done = subprocess.run([sys.executable, str(file), name, "-v"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=LONGEST)
    except subprocess.TimeoutExpired:
        return {f"{file.stem}.{name}": False}
    asked = next({one.name for one in found.body if isinstance(one, ast.FunctionDef) and one.name.startswith("test_")} for found in ast.parse(file.read_text(encoding="utf-8")).body if isinstance(found, ast.ClassDef) and found.name == name)
    failed, count = set(re.findall(r"^(?:FAIL|ERROR): (\w+)", done.stderr, re.M)), re.search(r"^Ran (\d+) test", done.stderr, re.M)
    whole = count and int(count[1]) == len(asked) and "skipped=" not in done.stderr and (done.returncode == 0 or failed and failed <= asked)
    return {f"{file.stem}.{name}.{test}": bool(whole) and test not in failed for test in asked}


def main():
    code = code_of(DATA)
    with ThreadPoolExecutor(4) as pool:
        tests = {name: passed for found in pool.map(run_group, [group for file in sorted(FOLDER.glob("test_*.py")) for group in groups(file)]) for name, passed in found.items()}
    failed = sorted(name for name, passed in tests.items() if not passed)
    print(f"{len(tests) - len(failed)} of {len(tests)} code tests passed.", *failed, sep="\n")
    look = [passed for name, passed in tests.items() if name.startswith("test_look.")]
    checks = {row["item"]: {"what": row["expected"], "passed": row["passed"]} for row in practice.run_checks()} | {check: {"what": what, "passed": bool(look) and all(look)} for check, what in IN_A_BROWSER.items()}
    print(f"{sum(one['passed'] for one in checks.values())} of {len(checks)} fixed checks passed.", *(name for name, one in checks.items() if not one["passed"]), sep="\n")
    own = [passed for name, passed in tests.items() if name.startswith(PASSWORDS)]
    if code_of(DATA) != code:
        sys.exit("The program changed while this ran, so nothing was saved.")
    files.write(PROJECT / "test-results" / "fixed-checks.json", {"at": f"{datetime.now():%Y-%m-%d %H:%M}", "program": code, "code_tests": len(tests), "failed": failed, "passwords": {"tests": len(own), "passed": bool(own) and all(own)},
                                   "checks": dict(sorted(checks.items(), key=lambda one: int(one[0][2:])))})
    sys.exit(bool(failed) or not all(one["passed"] for one in checks.values()))


if __name__ == "__main__":
    main()
