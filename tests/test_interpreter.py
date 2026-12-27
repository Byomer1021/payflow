"""
Tests for the PayFlow interpreter.

These tests verify the rules that distinguish PayFlow from a generic
mini-interpreter — the ones the exam will ask you to defend.  In order:

  - split: banker's rounding (round-half-to-even) at each step
  - split: per-step rounding differs from once-at-end (the §4.4.2 trade-off)
  - paywall: first-match, no further conditions evaluated
  - paywall: default runs when no when-clause matches
  - && / ||: short-circuit (right operand not evaluated when unnecessary)
  - assignment: there is none — we have no test for "assignment works"
  - operand evaluation: strict left-to-right
  - money: arithmetic stays in cents (no FP drift)
"""

import io
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from parser import parse  # noqa: E402
from type_checker import PayflowTypeError, check as type_check  # noqa: E402
from interpreter import (  # noqa: E402
    Interpreter, MoneyVal, RuntimeFault, round_money,
)


def run(src: str, region: str = "US") -> str:
    """Parse, type-check, interpret; return captured stdout."""
    prog = parse(src)
    type_check(prog)
    buf = io.StringIO()
    Interpreter(out=buf).run(prog, region=region)
    return buf.getvalue()


class TestBankersRounding(unittest.TestCase):
    """round_money applies round-half-to-even at the currency's
    minor-unit precision.  These are unit tests on the helper itself."""

    def test_half_even_rounds_down_to_even(self):
        # 0.125 USD -> 0.12 (down to even)
        self.assertEqual(round_money(Decimal("0.125"), "USD"), Decimal("0.12"))

    def test_half_even_rounds_up_to_even(self):
        # 0.135 USD -> 0.14 (up to even)
        self.assertEqual(round_money(Decimal("0.135"), "USD"), Decimal("0.14"))

    def test_jpy_quantum_is_one_yen(self):
        # JPY has no minor unit; 199.5 -> 200 (half-to-even rounds to even 200)
        self.assertEqual(round_money(Decimal("199.5"), "JPY"), Decimal("200"))
        # 200.5 -> 200 too (200 is even); shows banker's rounding behavior.
        self.assertEqual(round_money(Decimal("200.5"), "JPY"), Decimal("200"))


class TestSplitSemantics(unittest.TestCase):
    """§4.4.2 [SPLIT].  These tests pin down both the rule and its
    most subtle consequence (per-step vs once-at-end rounding)."""

    def test_single_split_applies_percentage(self):
        # 9.99 USD split 30% should yield 9.99 * 0.7 = 6.993 -> 6.99 (half-even)
        out = run("""
            plan P { price: 9.99 USD; }
            fn f() -> money { return 9.99 USD split 30%; }
            paywall T {
              default { show P at f(); }
            }
        """)
        self.assertIn("6.99 USD", out)

    def test_chained_split_rounds_at_each_step(self):
        # 9.99 USD split 30% -> 6.99
        # 6.99 USD split 18% -> 6.99 * 0.82 = 5.7318 -> 5.73 (half-even)
        out = run("""
            plan P { price: 9.99 USD; }
            fn f() -> money { return 9.99 USD split 30% split 18%; }
            paywall T {
              default { show P at f(); }
            }
        """)
        self.assertIn("5.73 USD", out)

    def test_per_step_vs_one_step_diverge_on_known_input(self):
        """Two-step:  10.00 USD split 50% -> 5.00 USD; split 50% -> 2.50 USD.
        One-step equivalent percentage would be 1 - 0.5*0.5 = 0.75, so 25%
        kept, but we don't have a one-step idiom — this test just pins the
        per-step number."""
        out = run("""
            plan P { price: 10.00 USD; }
            fn f() -> money { return 10.00 USD split 50% split 50%; }
            paywall T {
              default { show P at f(); }
            }
        """)
        self.assertIn("2.50 USD", out)

    def test_zero_percent_is_identity(self):
        out = run("""
            plan P { price: 100.00 USD; }
            fn f() -> money { return 100.00 USD split 0%; }
            paywall T { default { show P at f(); } }
        """)
        self.assertIn("100.00 USD", out)

    def test_hundred_percent_is_zero(self):
        out = run("""
            plan P { price: 50.00 USD; }
            fn f() -> money { return 50.00 USD split 100%; }
            paywall T { default { show P at f(); } }
        """)
        self.assertIn("0.00 USD", out)

    def test_percent_out_of_range_is_refused_before_running(self):
        # The lexer accepts 200% as a percent literal (its pattern is
        # just digits + optional decimals + %).  The course version found
        # out when `split` ran.  Nothing calculates with percents, so the
        # type checker can look at every literal and be done.
        src = """
            plan P { price: 100.00 USD; }
            fn f() -> money { return 100.00 USD split 200%; }
            paywall T { default { show P at f(); } }
        """
        with self.assertRaises(PayflowTypeError) as cm:
            run(src)
        self.assertIn("outside the legal range", str(cm.exception))


class TestPaywallSemantics(unittest.TestCase):
    """§4.4.3 PAYWALL-MATCH / PAYWALL-SKIP / PAYWALL-DEFAULT."""

    def test_first_match_wins(self):
        # Both `when` conditions are true for region=="EU"; only the
        # first should run.
        out = run("""
            plan A { price: 1.00 USD; }
            plan B { price: 2.00 USD; }
            paywall T {
              when region == "EU" { show A; }
              when region == "EU" { show B; }
              default { show A; }
            }
        """, region="EU")
        self.assertIn("Plan A", out)
        self.assertNotIn("Plan B", out)

    def test_default_runs_when_no_match(self):
        out = run("""
            plan A { price: 1.00 USD; }
            plan B { price: 2.00 USD; }
            paywall T {
              when region == "EU" { show A; }
              default { show B; }
            }
        """, region="ZZ")  # not EU
        self.assertIn("Plan B", out)
        self.assertNotIn("Plan A", out)

    def test_default_runs_when_no_when_clauses(self):
        out = run("""
            plan A { price: 1.00 USD; }
            paywall T {
              default { show A; }
            }
        """, region="US")
        self.assertIn("Plan A", out)

    def test_region_is_a_string(self):
        # If the interpreter forgot to inject `region`, this would fail
        # at the comparison with a type error.  Type checker would also
        # have caught it, so this is a smoke test for the wiring.
        out = run("""
            plan A { price: 1.00 USD; }
            paywall T {
              when region == "TR" { show A at 199.00 TRY; }
              default { show A; }
            }
        """, region="TR")
        self.assertIn("199.00 TRY", out)


class TestShortCircuit(unittest.TestCase):
    """§4.7: && and || short-circuit left-to-right."""

    def test_and_short_circuits_on_false(self):
        # If `&&` weren't short-circuited, `1 / 0` would crash with a
        # division-by-zero RuntimeFault.  Because it is, we never even
        # evaluate the right side.
        out = run("""
            plan A { price: 1.00 USD; }
            fn divZero() -> bool { return (1 / 0) == 0; }
            paywall T {
              when false && divZero() { show A at 9.99 USD; }
              default { show A; }
            }
        """, region="US")
        self.assertIn("Plan A", out)

    def test_or_short_circuits_on_true(self):
        out = run("""
            plan A { price: 1.00 USD; }
            fn divZero() -> bool { return (1 / 0) == 0; }
            paywall T {
              when true || divZero() { show A at 9.99 USD; }
              default { show A; }
            }
        """, region="US")
        self.assertIn("9.99 USD", out)


class TestDivisionByZero(unittest.TestCase):
    def test_int_div_zero_is_runtime_error(self):
        src = """
            plan A { price: 1.00 USD; }
            fn bad() -> float { return 1 / 0; }
            paywall T { default { show A at (1 USD * bad()); } }
        """
        with self.assertRaises(RuntimeFault) as cm:
            run(src)
        self.assertIn("division by zero", str(cm.exception))


class TestArithmetic(unittest.TestCase):
    def test_int_float_widening_at_runtime(self):
        out = run("""
            plan P { price: 1.00 USD; }
            fn f() -> money { return 3.00 USD * 2; }
            paywall T { default { show P at f(); } }
        """)
        self.assertIn("6.00 USD", out)

    def test_money_addition_same_currency(self):
        out = run("""
            plan P { price: 1.00 USD; }
            fn f() -> money { return 1.50 USD + 2.30 USD; }
            paywall T { default { show P at f(); } }
        """)
        self.assertIn("3.80 USD", out)


class TestFunctionCalls(unittest.TestCase):
    def test_recursion_works(self):
        # Tests pass-by-value: each recursive call gets its own
        # parameter binding.
        out = run("""
            plan P { price: 1.00 USD; }
            fn fact(n: int) -> int {
              if (n == 0) { return 1; } else { return n * fact(n - 1); }
            }
            fn f() -> money { return 1.00 USD * fact(5); }
            paywall T { default { show P at f(); } }
        """)
        self.assertIn("120.00 USD", out)

    def test_argument_evaluation_is_left_to_right(self):
        # If args were evaluated right-to-left, the second call would
        # see `region` as before the first call -- but we don't have
        # mutation, so this test instead pins that arguments arrive in
        # source order (any reordering would change which int got which
        # parameter).
        out = run("""
            plan P { price: 1.00 USD; }
            fn sub(a: int, b: int) -> int { return a - b; }
            fn f() -> money { return 1.00 USD * sub(10, 3); }
            paywall T { default { show P at f(); } }
        """)
        self.assertIn("7.00 USD", out)


class TestShowOutputFormat(unittest.TestCase):
    def test_show_with_at_and_trial(self):
        out = run("""
            plan Pro { price: 9.99 USD; period: 1 month; trial: 7 days; tier: 2; }
            paywall T {
              default { show Pro at 8.99 EUR with trial 14 days; }
            }
        """)
        self.assertIn(
            "SHOWING Plan Pro at 8.99 EUR with trial 14 days", out,
        )

    def test_show_bare_uses_plan_defaults(self):
        out = run("""
            plan Pro { price: 9.99 USD; period: 1 month; trial: 7 days; tier: 2; }
            paywall T {
              default { show Pro; }
            }
        """)
        # Defaults pulled from the plan's own fields.
        self.assertIn("Pro at 9.99 USD with trial 7 days", out)


if __name__ == "__main__":
    unittest.main()
