"""
Every program ends, and always in the same place.

The course version left the limits to Python: a recursion of a few hundred
calls ended in a Python traceback, at a depth that depended on the host.
"""

import io
import sys
import threading
import unittest
from decimal import getcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import interpreter  # noqa: E402
from interpreter import Interpreter, RuntimeFault  # noqa: E402
from parser import MAX_NESTING, MAX_OPERATORS, ParseError, parse  # noqa: E402
from type_checker import PayflowTypeError, check  # noqa: E402

PLAN = "plan Pro { price: 9.99 USD; trial: 7 days; }\n"
COUNT = ("fn down(n: int) -> int { if (n == 0) { return 0; } "
         "else { return 1 + down(n - 1); } }\n")


def run(functions: str, clauses: str = "") -> str:
    program = parse(f"{PLAN}{functions}\npaywall W {{ default {{ show Pro {clauses}; }} }}")
    check(program)
    out = io.StringIO()
    Interpreter(out=out).run(program)
    return out.getvalue().strip()


class TestRunning(unittest.TestCase):

    def stops(self, kind: str, *source) -> RuntimeFault:
        with self.assertRaises(RuntimeFault) as caught:
            run(*source)
        self.assertEqual(caught.exception.kind, kind)
        self.assertIn(kind, interpreter.FAULTS)
        return caught.exception

    def test_calls(self):
        most = interpreter.MAX_CALLS
        self.assertIn("at 999.00 USD", run(COUNT, f"at 1 USD * down({most - 1})"))
        fault = self.stops("too many nested calls", COUNT, f"at 1 USD * down({most})")
        self.assertEqual(fault.line, 2)
        self.stops("too many nested calls", "fn f(p: money) -> money { return f(p); }",
                   "at f(1 USD)")

    def test_steps(self):
        # Never more than 41 calls deep, but two calls at every level.
        fib = ("fn fib(n: int) -> int { if (n < 2) { return n; } "
               "else { return fib(n - 1) + fib(n - 2); } }")
        self.assertIn("at 55.00 USD", run(fib, "at 1 USD * fib(10)"))
        self.stops("too many steps", fib, "at 1 USD * fib(40)")

    def test_size_of_numbers(self):
        square = ("fn square(n: int, x: int) -> int { if (n == 0) { return x; } "
                  "else { return square(n - 1, x * x); } }")
        self.stops("number too large", square, "at 1 USD * square(20, 10)")
        self.stops("number too large", "", "at 999999999999999 USD * 2")
        with self.assertRaises(PayflowTypeError):
            run("", "at 1 USD * 9999999999999999")

    def test_what_is_shown_is_not_below_zero(self):
        self.stops("price below zero", "", "at 1.00 USD - 5.00 USD")
        self.stops("trial below zero", "", "with trial 7 days - 1 month")
        # ... and a zero has no sign.
        self.assertIn("at 0.00 USD", run("", "at 1.00 USD * 0 * -1"))

    def test_the_limit_of_python_is_put_back(self):
        before = sys.getrecursionlimit()
        run("")
        self.stops("price below zero", "", "at 1.00 USD - 5.00 USD")
        self.assertEqual(sys.getrecursionlimit(), before)


class TestParsing(unittest.TestCase):

    def test_brackets(self):
        def price(n):
            return "at " + "(" * n + "1 USD" + ")" * n
        self.assertIn("1.00 USD", run("", price(MAX_NESTING - 2)))
        with self.assertRaises(ParseError):
            run("", price(5000))

    def test_blocks_and_signs(self):
        with self.assertRaises(ParseError):
            parse("fn f() -> int { " + "if (true) { " * 5000 + "}" * 5000 + " }")
        with self.assertRaises(ParseError):
            parse("fn f() -> int { return " + "-" * 5000 + "1; }")

    def test_long_chains(self):
        def price(n):
            return "at 1 USD" + " + 1 USD" * n
        self.assertIn(f"at {MAX_OPERATORS}.00 USD", run("", price(MAX_OPERATORS - 1)))
        with self.assertRaises(ParseError):
            run("", price(5000))


class TestSameNumbersEverywhere(unittest.TestCase):

    def test_in_another_thread(self):
        # Python gives a new thread 28 digits, the interpreter asks for 50.
        third = "fn f() -> money { return 999999999999999 USD * (1 / 3) * 3; }"
        here, there = run(third, "at f()"), []
        worker = threading.Thread(target=lambda: there.append(run(third, "at f()")))
        worker.start()
        worker.join()
        self.assertEqual(there, [here])

    def test_the_host_keeps_its_own_precision(self):
        before = getcontext().prec
        run("", "at 9.99 USD / 7")
        self.assertEqual(getcontext().prec, before)


if __name__ == "__main__":
    unittest.main()
