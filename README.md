# PayFlow

**A small language for subscription plans, regional paywalls and revenue shares.**

PayFlow is statically typed. The lexer, parser, type checker and interpreter are written by hand
in plain Python, without a parser generator and without dependencies.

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

You can [run it in your browser](https://omercanatli.com/projects/payflow/).

## The promise

> A program that the type checker accepts either finishes or stops with one of six faults that
> [are listed below](#what-can-still-go-wrong). It never stops because two values do not fit together.

PayFlow began as a course project, and the version I handed in did not keep that promise. Adding dollars to
euros was a type error only when both amounts stood next to each other. As soon as they went through a
function, the checker said yes and the program stopped in the middle:

```payflow
fn add(a: money, b: money) -> money {
  return a + b;
}
... add(9.99 USD, 2.50 EUR) ...
```

Version 2 finds this before anything runs, because every `money` in a function now has a currency, even if nobody
wrote it down. The checker reads the body and works out which currencies have to be the same:

```console
$ python src/payflow.py examples/06_currencies.pf --signatures
fn total(net: money(a), tax: money(a)) -> money(a)
fn withFee(price: money(USD)) -> money(USD)
fn cheaper(x: money(a), y: money(a)) -> money(a)

$ python src/payflow.py examples/errors/type_err_currency_in_function.pf
Type error at line 19: function `add` needs `a` and `b` in one currency, got USD and EUR
```

The same letter means the same currency. `total` takes two amounts in any one currency. `withFee` adds
`1.00 USD` in its body, so it takes dollars.

### How it is tested

A promise about all programs cannot be tested with a handful of examples, so there are three nets:

* **Random programs.** [`tests/random_programs.py`](tests/random_programs.py) writes programs, most of them
  sensible and some with a mistake put in. The accepted ones run in five regions, and every value they compute is
  compared with the type the checker gave to that expression, its currency included.
* **Every operator on every pair of types.** The checker decides from types, the interpreter from values. Both
  must agree on all 1,573 combinations.
* **The other direction.** A checker that refuses everything would pass the first test. So programs that are
  correct by the way they are built must all be accepted.

A net can have holes too. So [`tests/test_soundness.py`](tests/test_soundness.py) also puts six mistakes into the type
checker on purpose, one at a time, and the random programs have to find each of them.

The course version and this one on the same random programs
([`scripts/compare_versions.py`](scripts/compare_versions.py)):

| 20,000 random programs, 5 regions | Course version | Version 2 |
|---|---:|---:|
| Accepted by the type checker | 5,451 | 8,454 |
| **Of those, went wrong while running** | 2,185 | 0 |
| &nbsp;&nbsp;arithmetic that the interpreter cannot do | 2,107 | 0 |
| &nbsp;&nbsp;a percent above 100 | 36 | 0 |
| &nbsp;&nbsp;a function ended without a result | 22 | 0 |
| &nbsp;&nbsp;a plan without a price was shown | 15 | 0 |
| &nbsp;&nbsp;two currencies met | 14 | 0 |
| &nbsp;&nbsp;something was shown that is not a price or a trial | 11 | 0 |

The share of programs that fail depends on how the generator writes them. The zero has to hold for any generator.

## What changed since the course version

The code I handed in is commit [`7470f02`](https://github.com/Byomer1021/payflow/tree/7470f02). Its
specification already promised most of what is in this table.

| The specification says | The course version | Version 2 |
|---|---|---|
| No calculation across currencies, checked before the program runs | Not through functions. It also refused `p + 1.00 USD` when `p` is a parameter | Currencies are worked out for every function |
| Strongly typed | `1.5 + 0.5` passed the check and stopped the program. `7 / 2` was an `int` with the value 3.5 | Both work. `/` gives a `float` |
| | A plan could cost `7 days`, or have no price | `price`, `period`, `trial` and `tier` are checked, a typing mistake in their names is found |
| | A function could end without a `return` | Every way through a function has to return |
| A percent lies between 0 and 100 | Found out while running | Checked in the source |
| Functions are pure | `show` was allowed in a function | Only in a paywall |
| Records are made with a constructor | There was none, so no program could hold a record | `Region(code: "TR", vat: 20%)` |
| One set of names for everything | Not enforced | Enforced |
| A declaration may use a later one | Not a plan or a record | All of them |
| The same program gives the same numbers everywhere | Recursion ended in a Python traceback, at a depth that depended on the machine. The digits depended on the thread | Fixed limits and a fixed precision |

Three things changed although nobody had promised them. `9.999 USD` is refused now and used to become `10.00 USD`
without a word. A duration keeps its months, so `1 month + 7 days` no longer turns into `37 days` and 12 months are 1
year. And a paywall never shows a price below zero.

48 of the 50 tests of the course version pass without a change. The other two expected `200%` and `1 / 0` to
have the types they had then.

## Language tour

### Money

`money` is an exact decimal amount with a currency. Results are rounded to the smallest unit of that
currency, half to even. There is no conversion between money and plain numbers.

```payflow
9.99 USD + 2.50 EUR     // type error
9.99 USD + 1            // type error
9.99 USD * 3            // 29.97 USD
```

A function may name its currency (`fn toBank(p: money(TRY)) -> money(TRY)`), and the checker holds the body to it.

### `split` takes a share away

```payflow
price split platformCut split vat
```

`split` rounds after **each** step of the chain. [`examples/05_rounding_divergence.pf`](examples/05_rounding_divergence.pf)
shows that this matters: `9.99 USD split 3% split 8%` is `8.91 USD` this way and would be `8.92 USD` if it
were rounded once at the end.

```console
$ python src/payflow.py examples/05_rounding_divergence.pf
SHOWING Plan Pro at 8.91 USD with trial 7 days
```

It binds looser than `+` and `-`, so `total + bonus split fee` means `(total + bonus) split fee`: add up the
revenue first, then take the cut.

### A paywall always has a `default`

The grammar asks for it. A paywall that forgets a region does not parse.

### Records and plans

```payflow
record Region {
  code:  string;
  vat:   percent;
  trial: duration;
}

fn turkey() -> Region {
  return Region(code: "TR", vat: 20%, trial: 1 month);
}
```

`turkey().vat` reads a field of a record and `Pro.price` a field of a plan. Two records are the same type only if they
have the same **name**. A `RefundRule` is not accepted as a `Plan` even with identical fields, because the money flows
the other way.

### Functions

There is no assignment and no loop. A function has no effect besides its result, so it can be read alone. `if` needs
braces on both branches, and comparisons do not chain (`a < b < c` is a parse error that suggests `a < b && b < c`).

## What can still go wrong

Six things, all of them in the output with a line number and exit code 1:

| Fault | When |
|---|---|
| `division by zero` | |
| `number too large` | From 10<sup>15</sup> on |
| `price below zero`, `trial below zero` | When it would be shown |
| `too many nested calls` | More than 1,000 |
| `too many steps` | More than 1,000,000 |

Because of the last two, every program ends.

## Quick start

Python 3.11 or newer. Nothing to install.

```console
$ python src/payflow.py examples/01_basic_plan.pf
SHOWING Plan Pro at 9.99 USD with trial 7 days
```

```
python src/payflow.py FILE [--region CODE] [--dump-ast] [--no-typecheck] [--no-run] [--signatures]
```

| Flag | Effect |
|---|---|
| `--region CODE` | The region the paywalls see. Default `US`. |
| `--signatures` | Print the function headers with the currencies the checker found out. |
| `--dump-ast` | Print the parsed AST, then continue. |
| `--no-typecheck` | Stop after parsing. |
| `--no-run` | Stop after type checking. |

Exit codes: `0` accepted, `1` lex, parse, type or runtime error, `2` usage error, `3` a hole in the type checker, which
the tests are there to prevent.

```console
$ python -m unittest discover -s tests
```

runs <!-- tests -->106<!-- /tests --> tests in about half a minute. `PAYFLOW_PROGRAMS=200000 python -m unittest tests.test_soundness` is the long
version. The commands and outputs in this file are run by the tests as well.

## Error messages

One line for each error, with the phase and the line number. The type checker reports all errors it finds.

```console
$ python src/payflow.py examples/errors/bad_01_missing_semi.pf
Parse error at line 5: expected `}` to close plan body (got IDENT 'trial')

$ python src/payflow.py examples/errors/bad_02_no_default.pf
Parse error at line 13: every `paywall` block must end with a `default` clause (got SEPARATOR '}')

$ python src/payflow.py examples/errors/bad_03_chained_cmp.pf
Parse error at line 3: comparison operators do not chain (write `a < b && b < c` instead of `a < b < c`) (got OPERATOR '<')

$ python src/payflow.py examples/errors/bad_05_bad_char.pf
Lex error at line 4: unexpected character '@'

$ python src/payflow.py examples/errors/type_err_missing_return.pf
Type error at line 8: function `promoPrice` can reach its end without a `return`

$ python src/payflow.py examples/errors/type_err_name_equiv.pf
Type error at line 26: function `applyTaxes` expects argument 1 (p) of type Plan, got RefundRule
```

## How it is built

```
source ──[lexer]──> tokens ──[parser]──> AST ──[type checker]──> AST ──[interpreter]──> stdout
```

| File | Purpose |
|---|---|
| [`src/lexer.py`](src/lexer.py) | Text to tokens |
| [`src/parser.py`](src/parser.py) | Recursive descent, one method for each rule of the grammar |
| [`src/ast_nodes.py`](src/ast_nodes.py) | The nodes of the tree and `--dump-ast` |
| [`src/type_checker.py`](src/type_checker.py) | Types, names and the currencies |
| [`src/interpreter.py`](src/interpreter.py) | Walks the tree |
| [`src/money.py`](src/money.py) | The currency table and the rounding. A new currency is one line |
| [`src/payflow.py`](src/payflow.py) | The command line |

The currencies are found by unification. Each `money` in a signature starts as an unknown, and `a + b`, `a < b` or a
second `return` ties two of them together. Functions may call each other in any order, so the bodies are checked in
rounds until no signature changes. Each round can only tie more unknowns together, and there are finitely many.

`+ - * /` and `split` are left-associative because the parser builds them in **loops**. Recursing first is how
hand-written parsers end up right-associative by accident.

**[docs/language-spec.md](docs/language-spec.md)** is the full specification: the grammar, the semantics of `split` and
`paywall`, the type system, scopes, precedence and the reasons behind the main decisions.

## About

PayFlow started in **CSE 341, Concepts of Programming Languages** at Gebze Technical University, a course that follows
Sebesta's book of the same name. The version that was handed in is commit `7470f02`. Version 2 came later and was not part of the course.

MIT, see [LICENSE](LICENSE).
