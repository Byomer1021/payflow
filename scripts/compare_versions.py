"""
The version handed in for the course and this one, on the same random programs.

    python scripts/compare_versions.py                  # writes results/compare.json

The programs come from tests/random_programs.py and use only what the course
version can parse.  They do not recurse, because the course version has no limit
of its own and a deep recursion ends in a Python traceback, which would say
more about the generator than about the type checker.

Each version checks every program and runs the ones it accepts in five regions.
"Went wrong" means that an accepted program stopped for a reason the type
checker is there to prevent, or showed something that is not a price.  Dividing
by zero is not in that list: no checker can rule it out.

The course version is read from git, so this needs a clone and not just the
files.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from random_programs import REGIONS, write  # noqa: E402

SUBMITTED = "7470f02"
MODULES = ("ast_nodes", "lexer", "parser", "type_checker", "interpreter")

# Runs in its own process, once per version: both have modules of the same name.
RUNNER = r"""
import io, json, sys
sys.path.insert(0, sys.argv[1])
from parser import parse
from type_checker import PayflowTypeError, check
from interpreter import Interpreter, RuntimeFault

def ends(program):
    for region in json.loads(sys.argv[2]):
        out = io.StringIO()
        try:
            Interpreter(out=out).run(program, region=region)
            yield "shown", out.getvalue()
        except RuntimeFault as fault:
            yield "fault", str(fault)
        except Exception as problem:
            yield type(problem).__name__, str(problem)

for source in json.load(sys.stdin):
    program = parse(source)
    try:
        check(program)
        refused = None
    except PayflowTypeError as error:
        refused = str(error)
    print(json.dumps([refused, list(ends(program))]))
"""

FAULTS = (("different currencies", "two currencies met"),
          ("not handled for", "arithmetic that the interpreter cannot do"),
          ("internal:", "two values that do not fit together"),
          ("without `return`", "a function ended without a result"),
          ("has no field `price`", "a plan without a price was shown"),
          ("outside the legal range", "a percent above 100"))
PRICE = re.compile(r"SHOWING Plan \w+ at -?\d+(\.\d+)? [A-Z]{3}"
                   r"( with trial -?\d+ (day|week|month|year)s?( [+-] \d+ (day|month)s?)?)?")


def problem(kind: str, text: str):
    """What went wrong in one run, None if nothing did."""
    if kind == "InternalError":
        return "two values that do not fit together"
    if kind == "fault":
        return next((name for mark, name in FAULTS if mark in text), None)
    if kind == "shown":
        good = all(PRICE.fullmatch(line) for line in text.splitlines())
        return None if good else "something was shown that is not a price or a trial"
    return "a Python traceback"


def results(source_dir: Path, programs: list) -> list:
    done = subprocess.run([sys.executable, "-I", "-c", RUNNER, str(source_dir), json.dumps(REGIONS)],
                          input=json.dumps(programs), capture_output=True, encoding="utf-8", check=True)
    return [json.loads(line) for line in done.stdout.splitlines()]


def compare(count: int, first_seed: int) -> dict:
    programs = [write(seed, submitted=True, recursion=False)
                for seed in range(first_seed, first_seed + count)]
    with tempfile.TemporaryDirectory() as old:
        for name in MODULES:
            text = subprocess.run(["git", "show", f"{SUBMITTED}:src/{name}.py"], cwd=ROOT,
                                  capture_output=True, check=True).stdout
            (Path(old) / f"{name}.py").write_bytes(text)
        versions = {"course": results(Path(old), programs), "v2": results(ROOT / "src", programs)}

    report = {"programs": count, "first_seed": first_seed, "regions": len(REGIONS), "submitted": SUBMITTED}
    bad = {}
    for name, rows in versions.items():
        bad[name] = [sorted({problem(*end) for end in ends} - {None}) for _, ends in rows]
        accepted = [i for i, (refused, _) in enumerate(rows) if refused is None]
        wrong = [i for i in accepted if bad[name][i]]
        report[name] = {"accepted": len(accepted), "accepted_and_went_wrong": len(wrong),
                        "reasons": dict(Counter(reason for i in wrong for reason in bad[name][i]).most_common())}
    old, new = versions["course"], versions["v2"]
    report["refused_by_course_accepted_by_v2"] = sum(a[0] is not None and b[0] is None
                                                     for a, b in zip(old, new))
    report["accepted_by_course_refused_by_v2"] = sum(a[0] is None and b[0] is not None
                                                     for a, b in zip(old, new))
    refused = [i for i, (error, _) in enumerate(new) if error is not None]
    report["v2"]["refused"] = len(refused)
    report["v2"]["refused_and_goes_wrong_if_run_anyway"] = sum(bool(bad["v2"][i]) for i in refused)
    return report


def table(report: dict) -> list:
    """The lines of the table in README.md.  tests/test_readme.py compares them."""
    old, new = report["course"], report["v2"]
    rows = [("Accepted by the type checker", old["accepted"], new["accepted"]),
            ("**Of those, went wrong while running**", old["accepted_and_went_wrong"], new["accepted_and_went_wrong"])]
    rows += [(f"&nbsp;&nbsp;{reason}", n, new["reasons"].get(reason, 0)) for reason, n in old["reasons"].items()]
    return [f"| {report['programs']:,} random programs, {report['regions']} regions | Course version | Version 2 |",
            "|---|---:|---:|",
            *(f"| {name} | {a:,} | {b:,} |" for name, a, b in rows)]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--programs", type=int, default=20_000)
    ap.add_argument("--first-seed", type=int, default=1_000_000, help="the tests use seeds from 0")
    ap.add_argument("--out", type=Path, default=ROOT / "results" / "compare.json")
    a = ap.parse_args()
    report = compare(a.programs, a.first_seed)
    a.out.parent.mkdir(exist_ok=True)
    a.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1), *table(report), sep="\n")
