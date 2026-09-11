# PayFlow

**A domain-specific language for subscription plans, regional paywall routing, and revenue-share arithmetic.**

PayFlow is a small, statically-typed language with a hand-written lexer, recursive-descent
parser, type checker, and tree-walking interpreter — no parser generators, no third-party
dependencies, pure Python.

```payflow
plan Pro {
  price:  9.99 USD;
  period: 1 month;
  trial:  7 days;
  tier:   2;
}

fn netRevenue(p: money, platformCut: percent, taxRate: percent) -> money {
  return (p split platformCut) split taxRate;
}

paywall Onboarding {
  when region == "EU" {
    show Pro at 8.99 EUR with trial 14 days;
  }
  when region == "TR" {
    show Pro at 199.00 TRY with trial 7 days;
  }
  default {
    show Pro;
  }
}
```

```console
$ python src/payflow.py examples/02_regional.pf --region EU
SHOWING Plan Pro at 8.99 EUR with trial 14 days

$ python src/payflow.py examples/02_regional.pf --region TR
SHOWING Plan Pro at 199.00 TRY with trial 7 days
```

---

## Why a DSL and not a library?

Three billing concepts are first-class *language* constructs, which moves a class of
bugs from run time to compile time.

### Money carries its currency in the type

`money` is not a float. It is a decimal amount tagged with a currency, and the type
checker refuses to mix tags:

```payflow
9.99 USD + 2.50 EUR     // type error, caught before execution
```

Arithmetic stays in the currency's minor unit using `Decimal`, so there is no
floating-point drift on money values.

### Regional dispatch is a block, not an if-chain

```payflow
paywall Onboarding {
  when region == "EU" { show Pro at 8.99 EUR with trial 14 days; }
  when region == "TR" { show Pro at 199.00 TRY with trial 7 days; }
  default             { show Pro; }
}
```

The `default` clause is **required by the grammar** — not checked semantically. A
paywall with an unhandled regional route cannot parse at all.

### `split` is a real operator with defined rounding

```payflow
price split platformCut split vat
```

`split` deducts a percentage and rounds to the currency's minor unit using **banker's
rounding**, at **each step** of the chain. That per-step rule is observable, and
[`examples/05_rounding_divergence.pf`](examples/05_rounding_divergence.pf) proves it:
`9.99 USD split 3% split 8%` yields `8.91 USD` per-step, where rounding once at the end
would yield `8.92 USD`.

```console
$ python src/payflow.py examples/05_rounding_divergence.pf
SHOWING Plan Pro at 8.91 USD with trial 7 days
```

`split` binds *looser* than `+` and `-`, so `total + bonus split fee` means
`(total + bonus) split fee` — total up the revenue, then take the cut, the way an
auditor reads a billing pipeline.

---

## Quick start

Requires **Python 3.8+**. No dependencies to install.

```console
$ git clone https://github.com/Byomer1021/payflow.git
$ cd payflow
$ python src/payflow.py examples/01_basic_plan.pf
SHOWING Plan Pro at 9.99 USD with trial 7 days
```

### CLI

```
python src/payflow.py FILE [--region CODE] [--dump-ast] [--no-typecheck] [--no-run]
```

| Flag | Effect |
|---|---|
| `--region CODE` | Region string supplied to paywall bodies. Default `US`. |
| `--dump-ast` | Print the parsed AST after parsing, then continue. |
| `--no-typecheck` | Stop after parsing (front-end only). |
| `--no-run` | Stop after type checking; do not execute. |

Exit codes: `0` accepted · `1` lex/parse/type/runtime error · `2` usage error.

### Tests

```console
$ python -m unittest discover -s tests
..................................................
----------------------------------------------------------------------
Ran 50 tests in 0.024s

OK
```

---

## Language tour

### Types

Seven primitives — `int`, `float`, `bool`, `string`, `money`, `percent`, `duration` —
plus one structured type, `record`.

```payflow
record Region {
  code: string;
  vat:  percent;
}
```

Records use **name equivalence**: two records are the same type only if they have the
same declared name. A `RefundRule` is rejected where a `Plan` is expected even when
their fields are identical, because they represent money flowing in opposite
directions.

### Functions are pure

There is no assignment operator anywhere in the language. Every function is pure, so a
reviewer can reason about one in isolation.

```payflow
fn pickTrial(isPromo: bool) -> duration {
  if (isPromo) {
    return 14 days;
  } else {
    return 7 days;
  }
}
```

`if` requires braces on both branches, so the dangling-else ambiguity does not exist.

### Comparisons do not chain

```payflow
return a < b < c;   // parse error, with a message suggesting `a < b && b < c`
```

`&&` and `||` short-circuit left to right, and operand evaluation order is
left-to-right and fully specified — the same program produces the same numbers on
every implementation.

---

## Error messages

Every failure is a single line naming the phase and the line number.

```console
$ python src/payflow.py examples/errors/bad_01_missing_semi.pf
Parse error at line 5: expected `}` to close plan body (got IDENT 'trial')

$ python src/payflow.py examples/errors/bad_02_no_default.pf
Parse error at line 13: every `paywall` block must end with a `default` clause (got SEPARATOR '}')

$ python src/payflow.py examples/errors/bad_03_chained_cmp.pf
Parse error at line 3: comparison operators do not chain (write `a < b && b < c` instead of `a < b < c`) (got OPERATOR '<')

$ python src/payflow.py examples/errors/bad_04_duplicate_at.pf
Parse error at line 11: duplicate `at` clause in `show` statement (got KEYWORD 'at')

$ python src/payflow.py examples/errors/bad_05_bad_char.pf
Lex error at line 4: unexpected character '@'

$ python src/payflow.py examples/errors/type_err_name_equiv.pf
Type error at line 26: function `applyTaxes` expects argument 1 (p) of type Plan, got RefundRule
```

---

## Architecture

```
source ──[lexer]──> tokens ──[parser]──> AST ──[type checker]──> AST ──[interpreter]──> stdout
```

Each phase is a separate module with its own exception type; the CLI translates any
failure into a one-line message and a non-zero exit code.

| File | Lines | Purpose |
|---|---|---|
| [`src/lexer.py`](src/lexer.py) | 278 | Hand-written lexer producing a token list |
| [`src/parser.py`](src/parser.py) | 542 | Hand-written recursive-descent parser |
| [`src/ast_nodes.py`](src/ast_nodes.py) | 302 | AST node dataclasses with a pretty-printer |
| [`src/type_checker.py`](src/type_checker.py) | 681 | Static analysis: name resolution, type rules, name equivalence |
| [`src/interpreter.py`](src/interpreter.py) | 593 | Tree-walking evaluator with `Decimal` money arithmetic |
| [`src/payflow.py`](src/payflow.py) | 159 | CLI driver |

Left-associativity of `+ - * /` and `split` is enforced by **loops** in the parser
(`_parse_add_expr`, `_parse_mul_expr`, `_parse_split_expr`), not by recursing before
consuming the operator — the usual way that hand-written parsers accidentally end up
right-associative.

```console
$ python src/payflow.py examples/01_basic_plan.pf --dump-ast
```

---

## Documentation

**[docs/language-spec.md](docs/language-spec.md)** — the full language specification:
complete EBNF grammar, big-step operational semantics for `split` and `paywall`, the
type system, scope and lifetime rules, the precedence table, and the design rationale
for each major decision with its accepted trade-off.

---

## Repository layout

```
src/         lexer, parser, AST, type checker, interpreter, CLI
examples/    valid programs
  errors/    programs that are meant to fail, one per error class
tests/       50 unit tests
docs/        language specification
```

---

## About

PayFlow was designed and implemented for **CSE 341 — Concepts of Programming
Languages** at Gebze Technical University, a course project in language design
following Sebesta's *Concepts of Programming Languages* (12th ed.). The specification
in `docs/` is the submitted design document, converted to Markdown.

The implementation is unchanged from the submitted version apart from import paths
adjusted for this repository's layout.

## License

MIT — see [LICENSE](LICENSE).
