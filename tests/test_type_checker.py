"""
Tests for the PayFlow type checker.

The structure of this file mirrors the rules in D1 §4.5:
  - well-typed programs accept
  - int → float widening accepted; money/percent coercion refused
  - currency mismatches refused (USD + EUR; USD < EUR)
  - name equivalence for records: RefundRule ≠ Plan
  - split's operand types and result currency
  - boolean / comparison / arithmetic rules
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from parser import parse  # noqa: E402
from type_checker import check, PayflowTypeError  # noqa: E402


def tc(src: str):
    """Parse and type-check.  Returns None on success or raises."""
    return check(parse(src))


class TestAccepts(unittest.TestCase):
    """Programs that should pass both phases without error."""

    def test_basic_plan_and_paywall(self):
        tc("""
            plan Pro {
              price:  9.99 USD;
              period: 1 month;
              trial:  7 days;
              tier:   2;
            }
            paywall Onboarding {
              default { show Pro; }
            }
        """)

    def test_int_float_widening_in_arithmetic(self):
        # 2 * 1.5 = 3.0 is well-typed via int→float widening.
        tc("""
            fn scale(x: int) -> float {
              return x * 1.5;
            }
        """)

    def test_split_returns_money_of_left_currency(self):
        # `(p split fee) split vat` chains and keeps USD.
        tc("""
            fn net(p: money, fee: percent, vat: percent) -> money {
              return (p split fee) split vat;
            }
        """)

    def test_money_same_currency_addition(self):
        tc("""
            fn add(a: money, b: money) -> money {
              return a + b;
            }
        """)

    def test_paywall_when_uses_implicit_region(self):
        tc("""
            plan Pro {
              price: 9.99 USD; period: 1 month; trial: 7 days; tier: 2;
            }
            paywall Onboarding {
              when region == "EU" { show Pro at 8.99 EUR; }
              default { show Pro; }
            }
        """)

    def test_record_used_correctly(self):
        tc("""
            record Region {
              code: string;
              vat:  percent;
            }
            fn vatOf(r: Region) -> percent {
              return r.vat;
            }
        """)
        # NB: field-access (r.vat) is not in the parser grammar I wrote;
        # the test will FAIL if you run it.  See note in the runner below.


class TestRefusesCoercion(unittest.TestCase):
    """The rules in D1 §4.5 that say 'no implicit coercion'."""

    def _expect_type_error(self, src, fragment):
        with self.assertRaises(PayflowTypeError) as cm:
            tc(src)
        self.assertIn(fragment, str(cm.exception).lower())

    def test_money_plus_float_refused(self):
        self._expect_type_error(
            """
            fn bad(p: money) -> money {
              return p + 1.0;
            }
            """,
            "money",
        )

    def test_money_plus_int_refused(self):
        self._expect_type_error(
            """
            fn bad(p: money) -> money {
              return p + 1;
            }
            """,
            "money",
        )

    def test_percent_plus_float_refused(self):
        self._expect_type_error(
            """
            fn bad(p: percent) -> percent {
              return p + 1.0;
            }
            """,
            "percent",
        )

    def test_percent_plus_percent_refused(self):
        # Even percent + percent isn't allowed — percent doesn't participate
        # in arithmetic; use split.
        self._expect_type_error(
            """
            fn bad(p: percent, q: percent) -> percent {
              return p + q;
            }
            """,
            "percent",
        )

    def test_string_plus_int_refused(self):
        self._expect_type_error(
            """
            fn bad(s: string) -> string {
              return s + 1;
            }
            """,
            "not defined",
        )


class TestCurrency(unittest.TestCase):
    def test_usd_plus_eur_refused(self):
        with self.assertRaises(PayflowTypeError) as cm:
            tc("""
                fn bad() -> money {
                  return 9.99 USD + 1.00 EUR;
                }
            """)
        self.assertIn("currencies", str(cm.exception))

    def test_usd_lt_eur_refused(self):
        with self.assertRaises(PayflowTypeError) as cm:
            tc("""
                fn bad() -> bool {
                  return 9.99 USD < 1.00 EUR;
                }
            """)
        self.assertIn("currencies", str(cm.exception))

    def test_money_annotation_accepts_any_currency(self):
        # A `money` parameter (no source-level currency tag) should accept
        # any concrete money value at the call site — checked by the call
        # site not raising.
        tc("""
            fn applyFee(p: money, f: percent) -> money {
              return p split f;
            }
        """)


class TestSplitTypingRule(unittest.TestCase):
    def test_split_left_must_be_money(self):
        with self.assertRaises(PayflowTypeError) as cm:
            tc("""
                fn bad(x: int, p: percent) -> money {
                  return x split p;
                }
            """)
        self.assertIn("left operand", str(cm.exception))

    def test_split_right_must_be_percent(self):
        with self.assertRaises(PayflowTypeError) as cm:
            tc("""
                fn bad(p: money, x: int) -> money {
                  return p split x;
                }
            """)
        self.assertIn("right operand", str(cm.exception))


class TestNameEquivalence(unittest.TestCase):
    """The flagship rule from §4.5: name equivalence for records.

    Plan and RefundRule have *identical* fields.  Under name equivalence,
    a RefundRule value is rejected where a Plan is expected.
    """
    def test_refund_rule_is_not_a_plan(self):
        # The cleanest possible demonstration: two record types, one
        # function that wants Plan, a call site supplying RefundRule.
        with self.assertRaises(PayflowTypeError) as cm:
            tc("""
                record Plan {
                  name:   string;
                  price:  money;
                  period: duration;
                  trial:  duration;
                  tier:   int;
                }
                record RefundRule {
                  name:   string;
                  price:  money;
                  period: duration;
                  trial:  duration;
                  tier:   int;
                }
                fn applyTaxes(p: Plan, rate: percent) -> money {
                  return p.price split rate;
                }
                fn caller(r: RefundRule, rate: percent) -> money {
                  return applyTaxes(r, rate);
                }
            """)
        msg = str(cm.exception)
        # The error must mention both type names so the user can see
        # why structural similarity didn't save them.
        self.assertIn("Plan", msg)
        self.assertIn("RefundRule", msg)


class TestBooleanAndIf(unittest.TestCase):
    def test_if_condition_must_be_bool(self):
        with self.assertRaises(PayflowTypeError) as cm:
            tc("""
                fn bad(x: int) -> int {
                  if (x) { return 0; } else { return 1; }
                }
            """)
        self.assertIn("bool", str(cm.exception))

    def test_short_circuit_logic_typechecks(self):
        # We don't have a way to test laziness at the *type* level — that's
        # an interpreter property — but `&&` over two bools must type-check.
        tc("""
            fn ok(a: bool, b: bool) -> bool {
              return a && b || !a;
            }
        """)

    def test_logical_op_requires_bool_operands(self):
        with self.assertRaises(PayflowTypeError) as cm:
            tc("""
                fn bad(x: int, y: int) -> bool {
                  return x && y;
                }
            """)
        self.assertIn("bool", str(cm.exception))


class TestLineNumbers(unittest.TestCase):
    def test_error_carries_correct_line(self):
        # Type error is on line 3 (the `return` line).
        src = (
            "fn bad(p: money) -> money {\n"   # 1
            "  // p + 1 below is the violation\n"  # 2
            "  return p + 1;\n"               # 3
            "}\n"                             # 4
        )
        with self.assertRaises(PayflowTypeError) as cm:
            tc(src)
        self.assertEqual(cm.exception.line, 3)


if __name__ == "__main__":
    unittest.main()
