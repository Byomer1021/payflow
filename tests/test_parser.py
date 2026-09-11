"""
Smoke tests for the PayFlow lexer + parser. Run with:

    python -m unittest discover -s tests -v

The tests exercise:
  - all three valid example programs round-trip through tokenize + parse
  - all five malformed programs raise an error with a sensible line number
  - left-associativity of `+`, `*`, and `split`
  - `split` precedence relative to `+` (split lower-priority, so `a + b
    split c` parses as `(a + b) split c`)
  - chained comparisons are rejected
"""

import os
import sys
import unittest
from pathlib import Path

# Make the package importable when running from the tests directory.
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from lexer import LexError, tokenize  # noqa: E402
from parser import ParseError, parse  # noqa: E402
from ast_nodes import (  # noqa: E402
    BinOp, SplitExpr, IntLit, Program,
)


EXAMPLES = ROOT / "examples"
ERRORS = EXAMPLES / "errors"


class TestValidExamples(unittest.TestCase):
    def test_all_valid_examples_parse(self):
        for name in ("01_basic_plan.pf", "02_regional.pf", "03_expressions.pf"):
            with self.subTest(name=name):
                src = (EXAMPLES / name).read_text()
                prog = parse(src)
                self.assertIsInstance(prog, Program)
                self.assertGreater(len(prog.decls), 0)


class TestMalformedExamples(unittest.TestCase):
    EXPECTED = [
        ("bad_01_missing_semi.pf",   ParseError),
        ("bad_02_no_default.pf",     ParseError),
        ("bad_03_chained_cmp.pf",    ParseError),
        ("bad_04_duplicate_at.pf",   ParseError),
        ("bad_05_bad_char.pf",       LexError),
    ]

    def test_all_malformed_examples_raise(self):
        for name, exc_cls in self.EXPECTED:
            with self.subTest(name=name):
                src = (ERRORS / name).read_text()
                with self.assertRaises(exc_cls) as cm:
                    parse(src)
                # Must mention a line number in the message
                msg = str(cm.exception)
                self.assertRegex(msg, r"line \d+")


def _expr(src: str):
    """Wrap an expression in a minimal valid program and return the
    parsed expression node from inside the function body."""
    full = f"fn _wrap() -> int {{ return {src}; }}"
    prog = parse(full)
    fn = prog.decls[0]
    return_stmt = fn.body.stmts[0]
    return return_stmt.value


class TestExpressionShapes(unittest.TestCase):
    def test_addition_is_left_associative(self):
        e = _expr("1 + 2 + 3")
        # Expect: BinOp('+', BinOp('+', 1, 2), 3)
        self.assertIsInstance(e, BinOp)
        self.assertEqual(e.op, "+")
        self.assertIsInstance(e.left, BinOp)
        self.assertEqual(e.left.op, "+")
        self.assertIsInstance(e.left.left, IntLit)
        self.assertEqual(e.left.left.value, 1)
        self.assertEqual(e.left.right.value, 2)
        self.assertEqual(e.right.value, 3)

    def test_multiplication_binds_tighter_than_addition(self):
        e = _expr("1 + 2 * 3")
        # Expect: BinOp('+', 1, BinOp('*', 2, 3))
        self.assertEqual(e.op, "+")
        self.assertIsInstance(e.left, IntLit)
        self.assertIsInstance(e.right, BinOp)
        self.assertEqual(e.right.op, "*")

    def test_split_lower_precedence_than_addition(self):
        # `a + b split c`  --> SplitExpr( (a + b), c )
        e = _expr("1 + 2 split 3")
        self.assertIsInstance(e, SplitExpr)
        self.assertIsInstance(e.left, BinOp)
        self.assertEqual(e.left.op, "+")

    def test_split_chains_left_associatively(self):
        # `a split b split c` --> SplitExpr( SplitExpr(a, b), c )
        e = _expr("1 split 2 split 3")
        self.assertIsInstance(e, SplitExpr)
        self.assertIsInstance(e.left, SplitExpr)
        self.assertIsInstance(e.left.left, IntLit)
        self.assertEqual(e.left.left.value, 1)


class TestLineNumbers(unittest.TestCase):
    def test_error_line_is_correct(self):
        src = (
            "plan Pro {\n"          # line 1
            "  price: 9.99 USD;\n"  # line 2
            "  period: 1 month\n"   # line 3 - missing ;
            "  trial: 7 days;\n"    # line 4 - parser errors here
            "}\n"                   # line 5
        )
        with self.assertRaises(ParseError) as cm:
            parse(src)
        # The offending token (`trial`) is on line 4.
        self.assertEqual(cm.exception.line, 4)


if __name__ == "__main__":
    unittest.main()
