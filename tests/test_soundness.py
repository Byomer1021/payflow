"""
Does the type checker keep its promise?

"A program it accepts either finishes or stops with one of the faults listed
in interpreter.FAULTS."  Random programs are checked, and the accepted ones run
in every region.  While they run, every value is compared with the type the
checker gave to the expression it came from, currencies included.

The default is a sample that takes a few seconds.  For a long run:

    PAYFLOW_PROGRAMS=200000 python -m unittest tests.test_soundness
"""

import io
import os
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import interpreter  # noqa: E402
import type_checker  # noqa: E402
from ast_nodes import BinOp, FieldAccess, MoneyLit, PercentLit  # noqa: E402
from interpreter import (  # noqa: E402
    DurationVal, FAULTS, Interpreter, MoneyVal, PercentVal, RecordVal, RuntimeFault,
)
from money import round_money  # noqa: E402
from parser import parse  # noqa: E402
from random_programs import REGIONS, write  # noqa: E402
from type_checker import (  # noqa: E402
    BoolT, DurationT, FloatT, IntT, MoneyT, PayflowTypeError, PercentT, RecordT,
    StringT, TypeChecker, currencies, find,
)

PROGRAMS = int(os.environ.get("PAYFLOW_PROGRAMS", 2000))
PLAIN = {IntT: (int,), FloatT: (int, Decimal), BoolT: (bool,), StringT: (str,)}


def codes(value) -> list:
    """The currencies inside a value, in the order of `currencies(type)`."""
    if isinstance(value, MoneyVal):
        return [value.currency]
    if isinstance(value, RecordVal):
        return [c for _, content in value.fields for c in codes(content)]
    return []


class Watcher(Interpreter):
    """An interpreter that compares every value with its static type."""

    def __init__(self, types: dict):
        super().__init__(out=io.StringIO())
        self.types = types
        self.values = 0
        # Inside a function the checker may only know that some amounts are in
        # one currency, not in which.  Each run of the body has its own answer.
        self.calls_open = [{}]

    def _exec_block(self, block, env):
        if not any(block is fn.body for fn in self.fns.values()):
            return super()._exec_block(block, env)
        self.calls_open.append({})
        value = super()._exec_block(block, env)
        self.calls_open.pop()
        return value

    def _eval(self, expr, env):
        value = super()._eval(expr, env)
        if not (isinstance(expr, FieldAccess) and id(expr) not in self.types):
            self.compare(value, self.types[id(expr)], expr)
        self.values += 1
        return value

    def compare(self, value, t, expr):
        if type(t) in PLAIN:
            good = type(value) in PLAIN[type(t)]
        elif isinstance(t, PercentT):
            good = type(value) is PercentVal and 0 <= value.value <= 100
        elif isinstance(t, DurationT):
            good = type(value) is DurationVal
        elif isinstance(t, MoneyT):
            good = (type(value) is MoneyVal
                    and round_money(value.amount, value.currency) == value.amount)
        elif isinstance(t, RecordT):
            good = type(value) is RecordVal and value.record == t.record
        else:
            good = False
        for cur, code in zip(currencies(t), codes(value)):
            cur = find(cur)
            known = cur.code or self.calls_open[-1].setdefault(cur, code)
            good = good and known == code
        if not good:
            raise AssertionError(f"line {expr.line}: {value!r} where the checker says {t!r}")


class RandomPrograms(unittest.TestCase):

    def outcome(self, source: str, checker_class=TypeChecker):
        """None if the program is refused, else how it ended in each region."""
        program = parse(source)
        checker = checker_class()
        try:
            checker.check(program)
        except PayflowTypeError:
            return None
        ends = []
        for region in REGIONS:
            runner = Watcher(checker.types)
            try:
                runner.run(program, region=region)
                ends.append("finished")
            except RuntimeFault as fault:
                self.assertIn(fault.kind, FAULTS)
                ends.append(fault.kind)
            self.values += runner.values
        return ends

    def setUp(self):
        self.values = 0
        # Random recursion rarely ends by itself.  Lower limits keep the test
        # quick, and test_limits.py covers the real ones.
        self.limits = interpreter.MAX_CALLS, interpreter.MAX_STEPS
        interpreter.MAX_CALLS, interpreter.MAX_STEPS = 60, 20_000

    def tearDown(self):
        interpreter.MAX_CALLS, interpreter.MAX_STEPS = self.limits


class TestSoundness(RandomPrograms):

    def test_what_is_accepted_never_goes_wrong(self):
        accepted, ends = 0, {}
        for seed in range(PROGRAMS):
            source = write(seed)
            try:
                result = self.outcome(source)
            except Exception as problem:            # InternalError, or Python's own
                self.fail(f"seed {seed}: {type(problem).__name__}: {problem}\n\n{source}")
            if result is not None:
                accepted += 1
                for end in result:
                    ends[end] = ends.get(end, 0) + 1
        # A checker that refuses everything would pass the loop above.
        self.assertGreater(accepted, PROGRAMS * 0.25)
        self.assertGreater(accepted, 0)
        self.assertLess(accepted, PROGRAMS * 0.9)
        self.assertGreater(ends["finished"], accepted)      # out of 5 regions each
        if PROGRAMS > 2000:
            print(f"\n{PROGRAMS:,} programs, {accepted:,} accepted, {self.values:,} values "
                  f"compared with their types, {ends}")

    def test_what_makes_sense_is_accepted(self):
        """Programs without a slip and in a single currency are well typed by
        the way they are built.  The checker may not refuse any."""
        for seed in range(PROGRAMS // 4):
            source = write(seed, slip=0, foreign=0)
            with self.subTest(seed=seed):
                try:
                    TypeChecker().check(parse(source))
                except PayflowTypeError as error:
                    self.fail(f"seed {seed}: {error}\n\n{source}")


def replaced(node, rule):
    """A type checker with another rule for one kind of expression."""
    return type("Changed", (TypeChecker,), {"_EXPR": {**TypeChecker._EXPR, node: rule}})


class NoReturnNeeded(TypeChecker):
    def _block(self, *args):
        super()._block(*args)
        return True


class OneRound(TypeChecker):
    def _shape(self):
        return []


def int_division(self, expr, scope):
    t = TypeChecker._binop(self, expr, scope)
    both = isinstance(self.types[id(expr.left)], IntT) and isinstance(self.types[id(expr.right)], IntT)
    return IntT() if expr.op == "/" and both else t


class TestTheNet(RandomPrograms):
    """Would random programs notice a mistake in the type checker?  Six are
    made here on purpose, most of them the ones of the course version."""

    MISTAKES = {
        "functions may end without a return": NoReturnNeeded,
        "7 / 2 is an int": replaced(BinOp, int_division),
        "any percent will do": replaced(PercentLit, lambda self, e, s: PercentT()),
        "any price will do": replaced(MoneyLit, lambda self, e, s: MoneyT(type_checker.Cur(e.currency))),
        "bodies are checked once": OneRound,
    }

    def found(self, checker_class) -> bool:
        for seed in range(3000):
            try:
                self.outcome(write(seed), checker_class)
            except Exception:
                return True
        return False

    def test_mistakes_are_found(self):
        for name, checker_class in self.MISTAKES.items():
            with self.subTest(name):
                self.assertTrue(self.found(checker_class))

    def test_ignored_currencies_are_found(self):
        original = type_checker.tie
        type_checker.tie = lambda a, b, line: True
        try:
            self.assertTrue(self.found(TypeChecker))
        finally:
            type_checker.tie = original


if __name__ == "__main__":
    unittest.main()
