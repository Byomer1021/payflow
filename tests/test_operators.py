"""
Every operator on every pair of types.

The type checker and the interpreter each decide on their own which operands
go together: one from the types, the other from the values it is handed.  The
two must agree on all combinations.  There are few enough to try them all.
"""

import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from interpreter import InternalError, Interpreter  # noqa: E402
from parser import parse  # noqa: E402
from type_checker import PayflowTypeError, check  # noqa: E402

VALUES = {
    "int": "3", "float": "1.5", "bool": "true", "string": '"TR"',
    "percent": "18%", "duration": "7 days",
    "dollars": "4.00 USD", "euros": "5.00 EUR",
    "dollar invoice": "Invoice(net: 4.00 USD)", "euro invoice": "Invoice(net: 5.00 EUR)",
    "refund": "Refund(net: 4.00 USD)",
}
BINARY = ("+", "-", "*", "/", "split", "==", "!=", "<", "<=", ">", ">=", "&&", "||")

PROGRAM = """
record Invoice {{ net: money; }}
record Refund  {{ net: money; }}
plan P {{ price: 1.00 USD; }}
paywall W {{ default {{ {} }} }}
"""


class TestOperators(unittest.TestCase):

    def both(self, statement: str):
        """(does the checker accept it, does the interpreter get through it)"""
        program = parse(PROGRAM.format(statement))
        try:
            check(program)
            accepted = True
        except PayflowTypeError:
            accepted = False
        try:
            Interpreter(out=io.StringIO()).run(program)
            ran = True
        except InternalError:
            ran = False
        return accepted, ran

    def agree(self, statements: dict) -> set:
        """The statements both accept, after making sure that they agree."""
        good = set()
        for name, statement in statements.items():
            with self.subTest(statement):
                accepted, ran = self.both(statement)
                self.assertEqual(accepted, ran, "checker accepts / interpreter runs")
            if accepted:
                good.add(name)
        return good

    def test_binary(self):
        def left(a, op):
            # `true || x` never looks at x.  With `false` the interpreter has to.
            return "false" if (a, op) == ("bool", "||") else VALUES[a]

        good = self.agree({(a, op, b): f"{left(a, op)} {op} {VALUES[b]};"
                           for a in VALUES for b in VALUES for op in BINARY})
        self.assertEqual({op for _, op, _ in good}, set(BINARY))
        # The rows people get wrong, written out.
        arithmetic = {g for g in good if g[1] in ("+", "-", "*", "/")}
        self.assertEqual({(a, b) for a, op, b in arithmetic if op == "+"}, {
            ("int", "int"), ("int", "float"), ("float", "int"), ("float", "float"),
            ("dollars", "dollars"), ("euros", "euros"), ("duration", "duration")})
        self.assertEqual({(a, b) for a, op, b in arithmetic if op == "/"}, {
            ("int", "int"), ("int", "float"), ("float", "int"), ("float", "float"),
            ("dollars", "int"), ("dollars", "float"), ("euros", "int"), ("euros", "float")})
        self.assertNotIn("percent", {t for a, _, b in arithmetic for t in (a, b)})
        self.assertEqual({(a, b) for a, op, b in good if op == "split"},
                         {("dollars", "percent"), ("euros", "percent")})
        self.assertNotIn(("dollar invoice", "==", "euro invoice"), good)
        self.assertNotIn(("dollar invoice", "==", "refund"), good)
        self.assertIn(("dollar invoice", "==", "dollar invoice"), good)

    def test_unary(self):
        good = self.agree({(op, a): f"{op}{VALUES[a]};" for a in VALUES for op in "-!"})
        self.assertEqual(good, {("-", "int"), ("-", "float"), ("!", "bool")})

    def test_places_that_want_one_type(self):
        for place, want in (("if ({}) {{ show P; }}", {"bool"}),
                            ("show P at {};", {"dollars", "euros"}),
                            ("show P with trial {};", {"duration"})):
            good = self.agree({a: place.format(VALUES[a]) for a in VALUES})
            self.assertEqual(good, want, place)


if __name__ == "__main__":
    unittest.main()
