"""
What the specification promises and the course version did not keep.

Each test here failed with the code that was handed in (commit 7470f02).  The
section numbers are those of docs/language-spec.md.
"""

import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from interpreter import Interpreter  # noqa: E402
from lexer import LexError  # noqa: E402
from parser import ParseError, parse  # noqa: E402
from type_checker import PayflowTypeError, check, signatures  # noqa: E402

PLAN = "plan Pro { price: 9.99 USD; trial: 7 days; }\n"


def run(source: str, region: str = "US") -> str:
    program = parse(source)
    check(program)
    out = io.StringIO()
    Interpreter(out=out).run(program, region=region)
    return out.getvalue().strip()


def shown(functions: str, clauses: str, region: str = "US") -> str:
    """What `show Pro <clauses>` prints with these functions around it."""
    text = run(f"{PLAN}{functions}\npaywall W {{ default {{ show Pro {clauses}; }} }}", region)
    return text.replace("SHOWING Plan Pro ", "").replace(" with trial 7 days", "")


class Promises(unittest.TestCase):

    def refused(self, source: str, *fragments: str) -> str:
        with self.assertRaises(PayflowTypeError) as caught:
            check(parse(source))
        for fragment in fragments:
            self.assertIn(fragment, str(caught.exception))
        return str(caught.exception)


class TestCurrencies(Promises):
    """Section 5: no coercion between different currencies, at type-check time."""

    ADD = "fn add(a: money, b: money) -> money { return a + b; }"
    FEE = "fn fee(p: money) -> money { return p + 1.00 USD; }"
    HALF = "fn half(p: money) -> money { return p / 2; }"

    def use(self, functions: str, price: str) -> str:
        return f"{PLAN}{functions}\npaywall W {{ default {{ show Pro at {price}; }} }}"

    def test_two_parameters_that_meet(self):
        self.refused(self.use(self.ADD, "add(1.00 USD, 2.00 EUR)"),
                     "line 3", "`a` and `b` in one currency", "USD and EUR")
        self.assertEqual(shown(self.ADD, "at add(1.00 USD, 2.00 USD)"), "at 3.00 USD")
        self.assertEqual(shown(self.ADD, "at add(1 JPY, 2 JPY)"), "at 3 JPY")

    def test_two_parameters_that_are_compared(self):
        for op in ("<", ">=", "=="):
            pick = (f"fn pick(a: money, b: money) -> money "
                    f"{{ if (a {op} b) {{ return a; }} else {{ return a * 2; }} }}")
            self.refused(self.use(pick, "pick(1.00 USD, 2.00 EUR)"), "USD and EUR")

    def test_a_literal_in_the_body_decides(self):
        # Refused by the course version, although nothing is wrong with it.
        self.assertEqual(shown(self.FEE, "at fee(2.00 USD)"), "at 3.00 USD")
        self.refused(self.use(self.FEE, "fee(2.00 EUR)"),
                     "argument 1 (p) of type money(USD), got money(EUR)")

    def test_a_result_has_the_currency_of_its_argument(self):
        self.assertEqual(shown(self.HALF, "at half(2.00 USD) + 1.00 USD"), "at 2.00 USD")
        self.refused(self.use(self.HALF, "half(2.00 USD) + half(2.00 EUR)"),
                     "different currencies (USD vs EUR)")
        self.refused(self.use(self.HALF, "half(2.00 USD) + 1.00 EUR"),
                     "different currencies (USD vs EUR)")

    def test_through_several_functions(self):
        chain = (self.ADD + "\nfn twice(p: money) -> money { return add(p, p); }"
                 "\nfn mixed(p: money, q: money) -> money { return add(twice(p), q); }")
        self.refused(self.use(chain, "mixed(1.00 USD, 1.00 EUR)"), "USD and EUR")
        self.assertEqual(shown(chain, "at mixed(1.00 EUR, 1.00 EUR)"), "at 3.00 EUR")

    def test_functions_that_call_each_other(self):
        # The addition is one call further on, so one pass is not enough.
        loop = """
            fn ping(n: int, a: money, b: money) -> money {
              if (n == 0) { return a; } else { return pong(n - 1, a, b); }
            }
            fn pong(n: int, a: money, b: money) -> money {
              return ping(n, a + b, b);
            }"""
        self.refused(self.use(loop, "ping(3, 1.00 USD, 1.00 EUR)"), "`a` and `b`")
        self.assertEqual(shown(loop, "at ping(3, 1.00 USD, 1.00 USD)"), "at 4.00 USD")

    def test_one_result_one_currency(self):
        self.refused("fn f(b: bool) -> money { if (b) { return 1.00 USD; } "
                     "else { return 1.00 EUR; } }", "USD", "EUR", "one currency")

    def test_a_currency_may_be_written_down(self):
        self.refused(self.use("fn f(p: money(EUR)) -> money { return p; }", "f(1.00 USD)"),
                     "money(EUR), got money(USD)")
        self.refused("fn f(p: money) -> money(EUR) { return p + 1.00 USD; }",
                     "return type money(EUR)", "produces money(USD)")
        with self.assertRaises(ParseError):
            parse("fn f(p: money(DEM)) -> money { return p; }")

    def test_what_was_found_out_can_be_read(self):
        source = "\n".join((self.ADD, self.FEE, "fn swap(a: money, b: money) -> money { return b; }"))
        self.assertEqual(signatures(parse(source)), [
            "fn add(a: money(a), b: money(a)) -> money(a)",
            "fn fee(p: money(USD)) -> money(USD)",
            "fn swap(a: money(a), b: money(b)) -> money(b)"])

    def test_prices_of_plans(self):
        self.refused(f"{PLAN}fn f() -> money {{ return Pro.price + 1.00 EUR; }}",
                     "different currencies (USD vs EUR)")

    def test_amounts_inside_records(self):
        record = "record Invoice { net: money; tax: money; }\n"
        total = record + "fn total(i: Invoice) -> money { return i.net + i.tax; }"
        self.refused(self.use(total, "total(Invoice(net: 1.00 USD, tax: 1.00 EUR))"), "total")
        self.assertEqual(shown(total, "at total(Invoice(tax: 1.00 EUR, net: 2.00 EUR))"),
                         "at 3.00 EUR")
        # Two currencies in one record are fine as long as nobody adds them.
        self.assertEqual(shown(record, "at Invoice(net: 1.00 USD, tax: 1.00 EUR).tax"),
                         "at 1.00 EUR")


class TestStrongTyping(Promises):
    """Section 5: strongly typed, and only `int` widens to `float`."""

    def test_float_arithmetic_works(self):
        self.assertEqual(shown("fn f() -> float { return 1.5 + 0.5 * 3; }", "at 1.00 USD * f()"),
                         "at 3.00 USD")

    def test_dividing_two_ints_gives_a_float(self):
        self.refused("fn f() -> int { return 7 / 2; }", "return type int", "produces float")
        self.assertEqual(shown("fn f() -> float { return 7 / 2; }", "at 1.00 USD * f()"),
                         "at 3.50 USD")

    def test_plans_are_checked(self):
        for fields, fragment in (("price: 7 days;", "`price` of a plan is money, got duration"),
                                 ('price: "cheap";', "`price` of a plan is money, got string"),
                                 ("price: 1 USD; trial: 3.00 EUR;", "`trial` of a plan is duration"),
                                 ("price: 1 USD; tier: 1.5;", "`tier` of a plan is int"),
                                 ("trial: 7 days;", "has no `price`"),
                                 ("price: 1 USD; price: 2 USD;", "sets `price` twice"),
                                 ("price: 1 USD; pirce: 2 USD;", "did you mean `price`?")):
            self.refused(f"plan Pro {{ {fields} }}", fragment)

    def test_every_way_through_a_function_returns(self):
        self.refused("fn f(b: bool) -> int { if (b) { return 1; } }", "without a `return`")
        self.refused("fn f() -> int { }", "without a `return`")
        self.refused("fn f(b: bool) -> int { if (b) { return 1; } else { 2; } }", "without a `return`")
        check(parse("fn f(b: bool) -> int { if (b) { return 1; } return 2; }"))

    def test_percents_lie_between_0_and_100(self):
        """Section 4.1."""
        self.refused("fn f(p: money) -> money { return p split 130%; }", "130%")
        self.refused(f"{PLAN}fn cut() -> percent {{ return 100.5%; }}", "100.5%")

    def test_a_price_is_not_rounded_behind_your_back(self):
        # 9.999 USD used to become 10.00 USD without a word.
        self.refused("plan Pro { price: 9.999 USD; }", "9.999 USD", "2 decimals")
        self.refused("plan Pro { price: 199.50 JPY; }", "199.50 JPY", "no decimals")
        check(parse("plan Pro { price: 199.00 JPY; }"))

    def test_all_errors_are_reported(self):
        with self.assertRaises(PayflowTypeError) as caught:
            check(parse("fn f() -> int { return x; }\n"
                        "fn g(p: money) -> money { return p + 1; }\n"
                        "plan Pro { price: 1 USD + 1 EUR; }"))
        self.assertEqual([e.line for e in caught.exception.errors], [1, 2, 3])


class TestNames(Promises):
    """Section 6."""

    def test_one_set_of_names(self):
        """6.1: a program may not declare both a record and a function `Plan`."""
        kinds = ("record X { a: int; }", "plan X { price: 1 USD; }",
                 "fn X() -> int { return 1; }", "paywall X { default { } }")
        for first in kinds:
            for second in kinds:
                self.refused(f"{first}\n{second}", "line 2", "`X` is already declared at line 1")

    def test_a_declaration_may_use_a_later_one(self):
        """6.2: forward references are permitted."""
        self.assertEqual(run("paywall W { default { show Pro; } }\n"
                             "plan Pro { price: base(); }\n"
                             "fn base() -> money { return 3.00 USD; }"),
                         "SHOWING Plan Pro at 3.00 USD")
        check(parse("record A { b: B; }\nrecord B { price: money; }"))

    def test_but_not_itself(self):
        self.refused("record A { b: B; }\nrecord B { a: A; }", "contains itself")
        self.refused("plan A { price: f(); }\nfn f() -> money { return A.price; }",
                     "defined in terms of itself")

    def test_only_plain_letters_and_digits(self):
        """2 and 6.1.  A raised 2 is a digit for Python, and int() then fails."""
        for source in ("plan Pro { price: 9\u00b2 USD; }", "plan \u00d6zel { price: 9 USD; }",
                       "plan Pro { price: \u0663 USD; }"):
            with self.assertRaises(LexError):
                parse(source)


class TestPureFunctions(Promises):
    """Section 7: every function is pure."""

    def test_a_function_shows_nothing(self):
        self.refused(f"{PLAN}fn f() -> int {{ show Pro; return 1; }}", "functions are pure")


class TestRecords(Promises):
    """Section 5: a record can be made and read.  There was no way to write one."""

    REGION = "record Region { code: string; vat: percent; }\n"

    def test_make_and_read(self):
        net = self.REGION + "fn net(p: money, r: Region) -> money { return p split r.vat; }"
        self.assertEqual(shown(net, 'at net(10.00 TRY, Region(code: "TR", vat: 20%))'), "at 8.00 TRY")

    def test_fields_are_checked(self):
        for value, fragment in (('Region(code: "TR")', "needs `vat`"),
                                ('Region(code: "TR", vat: 20%, vat: 1%)', "given twice"),
                                ('Region(code: "TR", vat: 20%, x: 1)', "no field `x`"),
                                ('Region(code: "TR", vat: 20)', "is percent, got int"),
                                ('Region("TR", 20%)', "Region(code: …, vat: …)")):
            self.refused(f"{self.REGION}fn f() -> Region {{ return {value}; }}", fragment)

    def test_name_equivalence_with_real_values(self):
        self.refused("record Plan { price: money; }\nrecord RefundRule { price: money; }\n"
                     "fn tax(p: Plan) -> money { return p.price split 18%; }\n"
                     "fn f() -> money { return tax(RefundRule(price: 1.00 USD)); }",
                     "line 4", "type Plan, got RefundRule")


class TestDurations(Promises):
    """Section 4.1: a duration is a number and a unit.  The course version
    turned both sides into days to order them but not to compare them for
    equality, with 30 days to a month and 365 to a year."""

    def holds(self, comparison: str) -> bool:
        f = f"fn f() -> money {{ if ({comparison}) {{ return 1 USD; }} else {{ return 0 USD; }} }}"
        return shown(f, "at f()") == "at 1.00 USD"

    def test_units_that_are_the_same(self):
        for a, b in (("1 week", "7 days"), ("12 months", "1 year"), ("0 days", "0 years")):
            self.assertTrue(self.holds(f"{a} == {b}"), (a, b))
            self.assertFalse(self.holds(f"{a} < {b}"), (a, b))

    def test_exactly_one_of_less_equal_greater(self):
        spans = ("1 day", "7 days", "1 week", "30 days", "1 month", "31 days", "52 weeks",
                 "12 months", "1 year", "365 days", "366 days")
        for a in spans:
            for b in spans:
                held = [op for op in ("<", "==", ">") if self.holds(f"{a} {op} {b}")]
                self.assertEqual(len(held), 1, (a, b, held))

    def test_a_month_stays_a_month(self):
        # This printed "37 days".
        self.assertEqual(shown("", "with trial 1 month + 7 days"),
                         "at 9.99 USD with trial 1 month + 7 days")
        self.assertEqual(shown("", "with trial 1 month - 7 days"),
                         "at 9.99 USD with trial 1 month - 7 days")
        self.assertEqual(shown("", "with trial 2 weeks + 1 day"), "at 9.99 USD with trial 15 days")
        self.assertEqual(shown("", "with trial 2 weeks"), "at 9.99 USD with trial 2 weeks")


if __name__ == "__main__":
    unittest.main()
