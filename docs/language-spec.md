# PayFlow: Language Specification

> Design specification for PayFlow, a DSL for subscription plans, regional paywall
> routing, and revenue-share arithmetic.
>
> Written for CSE 341 (Concepts of Programming Languages), Gebze Technical University.
> Section numbering and terminology follow Sebesta, *Concepts of Programming
> Languages*, 12th ed.

**Author:** Ömer Can Atlı

This is version 2. The version submitted for the course is
[commit `7470f02`](https://github.com/Byomer1021/payflow/blob/7470f02/docs/language-spec.md).
[Section 9](#9-changes-since-the-submitted-version) lists what is different and why.

---

## Table of contents

1. [Language overview](#1-language-overview)
2. [Lexical structure](#2-lexical-structure)
3. [Syntax (EBNF)](#3-syntax-ebnf)
4. [Semantics](#4-semantics)
5. [Type system](#5-type-system)
6. [Names, binding, scope, lifetime](#6-names-binding-scope-and-lifetime)
7. [Expressions and assignment](#7-expressions-and-assignment)
8. [Design rationale](#8-design-rationale)
9. [Changes since the submitted version](#9-changes-since-the-submitted-version)

---

## 1. Language overview

**Language name:** PayFlow

### Intended domain

PayFlow is a domain-specific language for declaring mobile-app subscription plans,
managing regional paywall routing, and computing revenue-share calculations that
account for platform fees, VAT, and partner splits.

### Why this is a DSL and not a generic script

A general-purpose language like Python could perform these computations. PayFlow's
claim is narrower and sharper: it makes core billing concepts *first-class language
constructs*, which moves an entire class of logic errors from run time to compile
time.

- **Money is strictly typed, not a generic number.** With a currency-tagged `money`
  primitive, `9.99 USD + 2.50 EUR` is a static type error rather than a silent
  runtime bug. General-purpose languages do not offer this out of the box.

- **Regional dispatch is a first-class construct.** Subscription paywalls vary by
  country: price points, trial lengths, legal disclaimers. The `paywall` block with
  its `when region == ...` clauses expresses this declaratively. In a generic
  language the same logic becomes fragile nested `if`-chains scattered across the
  codebase.

- **Revenue splits are treated as chains.** The domain-specific `split` operator
  expresses `price split appStoreFee split vat` directly, capturing associativity and
  deterministic rounding semantics (banker's rounding to the currency's minor unit)
  that ordinary arithmetic operators cannot represent cleanly.

### Sample program

```payflow
plan Pro {
  price:    9.99 USD;
  period:   1 month;
  trial:    7 days;
  tier:     2;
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

### Evaluation criteria (Sebesta Ch. 1)

| Criterion | Stance | Reasoning |
|---|---|---|
| **Readability** | Prioritized | Plans, paywalls, and splits read like a product specification. A non-programmer product manager can audit a `paywall` block and verify regional routing. |
| **Reliability** | Prioritized | In a financial context, bugs equal lost revenue. Currency tags and unit-bearing durations catch real production bugs at type-check time, such as cross-currency arithmetic, or `30` that could mean `30%` or `0.30`. |
| **Writability** | Mostly prioritized | Concise paywall declarations and a chainable `split` operator keep the language dense in domain meaning per line. |
| **Execution cost** | Knowingly sacrificed | PayFlow is interpreted, has no JIT, and uses arbitrary-precision decimals for money. Paywall evaluation happens roughly once per user session and is not latency-critical, so trading speed for reliability is correct here. |
| **Compiler cost** | Knowingly sacrificed | Building a custom front end costs more upfront than writing a generic script. The cost is front-loaded to make writing and maintaining the actual billing rules cheaper and safer over time. |

---

## 2. Lexical structure

The lexical analyzer processes source text sequentially. Whitespace and comments are
skipped between tokens. PayFlow supports end-of-line comments starting with `//` and
non-nesting block comments enclosed in `/* ... */`.

### Token categories

| Category | Pattern | Examples |
|---|---|---|
| `IDENT` | `[a-zA-Z_][a-zA-Z0-9_]*` (and not a keyword) | `Pro`, `netRevenue`, `taxRate` |
| `INT_LIT` | `[0-9]+` | `7`, `199` |
| `DEC_LIT` | `[0-9]+\.[0-9]+` | `9.99`, `0.30` |
| `PCT_LIT` | `[0-9]+(\.[0-9]+)?%` | `30%`, `8.5%` |
| `STRING_LIT` | `"([^"\\]|\\.)*"` | `"hello"`, `"EU"` |

### Reserved keywords

```
plan  paywall  record  fn  return  if  else  when  default
show  with  at  trial  true  false
int  float  bool  money  percent  duration  string  split
```

`trial` is a *contextual* keyword: it is reserved only inside `show` statements, so
that field names like `trial: 7 days;` remain legal inside a `plan` body.

### Domain-specific literal modifiers

- **Currency codes:** `USD`, `EUR`, `TRY`, `GBP`, `JPY`
- **Duration units:** `day`, `days`, `week`, `weeks`, `month`, `months`, `year`, `years`

### Design note on literals

`money` and `duration` are **not** single lexical tokens. They are assembled at the
grammar level as `(INT_LIT | DEC_LIT) currency` and `INT_LIT duration_unit`. This
keeps the lexer regular, because it never has to track a dynamic currency list.

Letters and digits are the ones in the table above and no others. A money literal may not be
finer than its currency: `9.999 USD` and `199.50 JPY` are type errors, not rounded prices.

`PCT_LIT`, by contrast, *is* a single lexical token, because `%` is unambiguous in
PayFlow and is not used as a standalone operator.

### Operators and separators

- **Arithmetic:** `+` `-` `*` `/`
- **Comparison:** `==` `!=` `<` `<=` `>` `>=`
- **Logical:** `&&` `||` `!`
- **Assignment / return:** `=` `->`
- **Separators:** `(` `)` `{` `}` `,` `;` `:`

---

## 3. Syntax (EBNF)

Notation follows Sebesta §3.1–3.2. Braces `{ X }` mean zero or more repetitions
(which also encodes left-associativity). Brackets `[ X ]` mean optional.

```ebnf
(* Top level declarations *)
program        ::= { top_decl }
top_decl       ::= record_decl | plan_decl | paywall_decl | fn_decl

(* Type and record declarations *)
record_decl    ::= "record" IDENT "{" field_list "}"
field_list     ::= field { ";" field } [ ";" ]
field          ::= IDENT ":" type

(* Plan declarations: fields initialized inline *)
plan_decl      ::= "plan" IDENT "{" plan_field_list "}"
plan_field_list::= plan_field { ";" plan_field } [ ";" ]
plan_field     ::= IDENT ":" expr

(* Paywall: routing block. The 'default' clause is mandatory for exhaustiveness. *)
paywall_decl   ::= "paywall" IDENT "{" { when_clause } default_clause "}"
when_clause    ::= "when" expr block
default_clause ::= "default" block

(* Functions *)
fn_decl        ::= "fn" IDENT "(" [ param_list ] ")" "->" type block
param_list     ::= param { "," param }
param          ::= IDENT ":" type
type           ::= "int" | "float" | "bool" | "percent" | "duration" | "string"
                 | "money" [ "(" currency ")" ] | IDENT

(* Statements and blocks *)
block          ::= "{" { stmt } "}"
stmt           ::= return_stmt | if_stmt | show_stmt | expr_stmt
return_stmt    ::= "return" expr ";"
if_stmt        ::= "if" "(" expr ")" block [ "else" block ]
show_stmt      ::= "show" IDENT { show_clause } ";"
show_clause    ::= "at" expr | "with" "trial" expr     (* each at most once *)
expr_stmt      ::= expr ";"

(* Expressions: lowest precedence at top, highest at bottom. *)
expr           ::= or_expr
or_expr        ::= and_expr { "||" and_expr }
and_expr       ::= cmp_expr { "&&" cmp_expr }
cmp_expr       ::= split_expr [ cmp_op split_expr ]    (* non-chainable *)
cmp_op         ::= "==" | "!=" | "<" | "<=" | ">" | ">="
split_expr     ::= add_expr { "split" add_expr }
add_expr       ::= mul_expr { ("+" | "-") mul_expr }
mul_expr       ::= unary_expr { ("*" | "/") unary_expr }
unary_expr     ::= ("-" | "!") unary_expr | primary
primary        ::= atom { "." IDENT }                  (* field access *)
atom           ::= money_lit | duration_lit | PCT_LIT | DEC_LIT | INT_LIT
                 | STRING_LIT | "true" | "false" | record_value | call_or_var
                 | "(" expr ")"
call_or_var    ::= IDENT [ "(" [ arg_list ] ")" ]
arg_list       ::= expr { "," expr }
record_value   ::= IDENT "(" named_arg { "," named_arg } ")"
named_arg      ::= IDENT ":" expr

(* Domain literals as parse-level units *)
money_lit      ::= (DEC_LIT | INT_LIT) currency
currency       ::= "USD" | "EUR" | "TRY" | "GBP" | "JPY"
duration_lit   ::= INT_LIT duration_unit
duration_unit  ::= "day" | "days" | "week" | "weeks"
                 | "month" | "months" | "year" | "years"
```

Brackets and blocks may be nested 50 levels deep and an expression may be 150 operators
deep. The numbers are part of the language, so that every implementation accepts the same
programs.

### Key grammar decisions

**Record values name their fields.** `Region(code: "TR", vat: 20%)` looks like a call, and
the colon after the first name tells the two apart. Braces would have been the other choice, but
`when region == home { ... }` could then be read in two ways.

**Field access** belongs to the primary level, so it binds tighter than every binary operator:
`a.b + c` is `(a.b) + c`.

**Dangling-else prevention.** Per Sebesta §3.4, the classic dangling-else ambiguity
is avoided outright by requiring the `block` non-terminal (braces) on both branches of
`if`. There is no statement form of `if` that takes a bare statement.

**`split` precedence.** `split` sits *below* the additive operators, so
`price + bonus split fee` parses as `(price + bonus) split fee`. Applying a percentage
fee to the already-totalled revenue is what standard financial practice expects.

**Left-associativity via iteration.** `{ "split" add_expr }` encodes
left-associativity: `a split b split c` is `(a split b) split c`. This is what
cascading deductions require: take the App Store fee first, then VAT from the
remainder.

**`show` strictness.** The grammar enforces at-most-one `at` clause and at-most-one
`with trial` clause, rather than permitting repetition. `show Pro at X at Y` is a
parse error, not a last-one-wins silent surprise.

**Paywall exhaustiveness.** The `default` block is encoded in `paywall_decl` itself.
Making it a *syntactic* requirement rather than a semantic check guarantees that a
program with an unhandled regional route cannot parse at all.

---

## 4. Semantics

PayFlow's dynamic semantics are given in big-step (natural) operational style,
following Sebesta §3.5.3. Judgements have the form ⟨e, σ⟩ ⇓ v for expressions and
⟨s, σ⟩ ⇓ σ′ for statements, where σ is the environment mapping in-scope names to
values.

### 4.1 Notation and value space

Values inhabit one of the following sets:

| Set | Contents |
|---|---|
| ℤ | mathematical integers |
| ℝ | mathematical reals (abstracting decimal representation) |
| 𝔹 | {true, false} |
| 𝓜 | pairs (a, c) where a ∈ ℝ and c is a currency tag |
| 𝓟 | rationals in [0, 100] (percent values) |
| 𝓓 | pairs (m, d) of months and days, both in ℤ |
| 𝓢 | finite character sequences (strings) |
| 𝓡 | a record name with a value for each of its fields |

Every number is smaller than 10¹⁵ in size. `float` is a decimal number with 50 significant digits,
so ℝ stands for those and not for binary floating point.

We write `round_c(x)` for the function taking a real `x` to the minor-unit precision
of currency `c` (two fractional digits for USD, for example). The rounding mode is
**banker's rounding** (round-half-to-even), chosen for reliability.

### 4.2 Semantics of `split`

`split` takes a `money` left operand and a `percent` right operand and yields the
money remaining after the percentage is deducted, rounded to the currency's minor
unit.

```
  ⟨e₁, σ⟩ ⇓ (a, c)      ⟨e₂, σ⟩ ⇓ p
─────────────────────────────────────────────  [SPLIT]
⟨e₁ split e₂, σ⟩ ⇓ (round_c(a · (1 − p/100)), c)
```

For a chained expression, left-associativity and [SPLIT] together give:

```
  ⟨e₁, σ⟩ ⇓ (a, c)   ⟨e₂, σ⟩ ⇓ p₂   ⟨e₃, σ⟩ ⇓ p₃
─────────────────────────────────────────────────────  [SPLIT-CHAIN, derived]
⟨e₁ split e₂ split e₃, σ⟩ ⇓ (round_c(round_c(a · (1−p₂/100)) · (1−p₃/100)), c)
```

Note the nested `round_c`: rounding happens **per step**, not once at the end. This is
a deliberate and *observable* design decision:
[`examples/05_rounding_divergence.pf`](../examples/05_rounding_divergence.pf) picks
percentages where the two candidate rules disagree (`9.99 USD split 3% split 8%` is
`8.91` per-step, `8.92` once-at-end), so the interpreter's output empirically settles
which rule is implemented.

### 4.3 Semantics of `paywall`

A `paywall` block evaluates a sequence of `when` clauses (wᵢ = `when` eᵢ Bᵢ), falling
through to B_default.

```
  ⟨e₁, σ⟩ ⇓ true       ⟨B₁, σ⟩ ⇓ σ′
──────────────────────────────────────────────────────────  [PAYWALL-MATCH]
⟨paywall N { w₁ … wₖ default B_default }, σ⟩ ⇓ σ′

  ⟨e₁, σ⟩ ⇓ false     ⟨paywall N { w₂ … wₖ default B_default }, σ⟩ ⇓ σ′
──────────────────────────────────────────────────────────────────────  [PAYWALL-SKIP]
⟨paywall N { w₁ w₂ … wₖ default B_default }, σ⟩ ⇓ σ′

  ⟨B_default, σ⟩ ⇓ σ′
─────────────────────────────────────────────────  [PAYWALL-DEFAULT]
⟨paywall N { default B_default }, σ⟩ ⇓ σ′
```

[PAYWALL-MATCH] fires on the **first** matching clause and evaluates no further
conditions.

### 4.4 Durations

A week is 7 days and a year is 12 months. A month is not a fixed number of days, so months and
days are kept apart: `1 month + 7 days` is one month and seven days, on whatever date it begins.

To compare two durations, a month counts as the average month of the calendar. 400 years have
4,800 months and 146,097 days, which makes a month longer than 30 days and shorter than 31. For any two
durations exactly one of `<`, `==` and `>` holds.

### 4.5 Ways to stop

A program that passed the type checker finishes, or stops with a line number and one of these:

| Fault | Cause |
|---|---|
| division by zero | `/` with 0 or 0.0 on the right |
| number too large | a result of 10¹⁵ or more |
| price below zero | `show` with a negative price |
| trial below zero | `show` with a negative trial |
| too many nested calls | more than 1,000 |
| too many steps | more than 1,000,000 evaluated expressions |

There are no loops, so a program that never ends is one that keeps calling itself. The last two limits
stop it, and **every program ends**.

---

## 5. Type system

### Primitive types

PayFlow has seven primitive types: `int`, `float`, `bool`, `string`, `money`,
`percent`, `duration`.

### Structured type: `record`

A `record` declares a named, ordered collection of typed fields. A value is made with
`Name(field: value, ...)`, which has to give every field once, in any order. The values are
evaluated in the order in which they are written. Field access is by name, and fields are immutable after
construction. A record may contain other records but not itself.

### Plans

| Field | Type | |
|---|---|---|
| `price` | `money` | required |
| `period` | `duration` | |
| `trial` | `duration` | |
| `tier` | `int` | |

A plan has no other fields. `Pro.price` reads one. A plan may use functions and other plans, but not
itself, directly or through a function.

### Strong typing and coercion (Sebesta §6.12, §7.4)

PayFlow is **strongly typed**. The interpreter provides no dynamic casting. The only
implicit coercion is the widening of `int` to `float` in mixed-mode arithmetic.

There is **no** coercion between `money` and `float`, and **none** between different
currencies. `9.99 USD + 2.50 EUR` is rejected at type-check time.

`/` on two numbers gives a `float`, also when both are `int`.

### Currencies in functions

`money` in a signature means "money in some currency", and `money(USD)` means dollars. The type
checker works out the rest from the body. Each `money` of the signature gets an unknown currency, written with
a letter below. Two rules tie them together:

- Two amounts that are added, subtracted or compared are in one currency.
- All amounts a function returns are in one currency.

`split`, `*` and `/` keep the currency of the amount.

| Function | What the checker finds out |
|---|---|
| `fn add(a: money, b: money) -> money { return a + b; }` | `(money(a), money(a)) -> money(a)` |
| `fn fee(p: money) -> money { return p + 1.00 USD; }` | `(money(USD)) -> money(USD)` |
| `fn second(a: money, b: money) -> money { return b; }` | `(money(a), money(b)) -> money(b)` |

At every call the letters are free again, so `add` works for dollars in one place and for euros in another, but
`add(1.00 USD, 1.00 EUR)` is a type error. Amounts inside a record have a currency each and are treated in the same way.

Functions may be recursive and may be declared in any order. The checker starts with the freest signatures and goes over the
bodies until nothing changes. A round can only tie unknowns together, so this ends.

### Every function returns

Each way through the body of a function has to end in a `return`.

### Type equivalence (Sebesta §6.14)

PayFlow uses **name equivalence** for records. Two record types are equivalent only if
they have the same declared name. Passing a `RefundRule` to a function expecting a
`Plan` is a compile-time type error, even when the two records are structurally
identical. See
[`examples/errors/type_err_name_equiv.pf`](../examples/errors/type_err_name_equiv.pf).

### Soundness

> If the type checker accepts a program, running it ends normally or with one of the faults of
> section 4.5, in every region.

In other words, no accepted program ever applies an operator to values it is not defined on, reads a name or a field that is not
there, or shows something that is not a price. This is tested and not proved:
[`tests/test_soundness.py`](../tests/test_soundness.py) runs random programs and compares every value with its static type, and
[`tests/test_operators.py`](../tests/test_operators.py) tries every operator on every pair of types.

---

## 6. Names, binding, scope, and lifetime

Terminology follows Sebesta Ch. 5.

### 6.1 Legal identifiers

An identifier begins with a letter (`a`–`z`, `A`–`Z`) or underscore, followed by zero
or more letters, digits, or underscores. Identifiers are case-sensitive: `taxRate` and
`TaxRate` are distinct. There is no length limit, because readability (§1.3.1) outweighs the
marginal cost of longer symbol-table keys.

Reserved words cannot be used as identifiers. Reserving currency codes (`USD`) and
duration units (`days`) is a deliberate trade-off: it forbids naming a variable `USD`,
but lets the lexer parse domain literals without contextual disambiguation.

PayFlow also enforces a **unified namespace**: a program may not declare both a
`record Plan` and a top-level function named `Plan`. Records, plans, functions and paywalls
share it. This sacrifices a little
writability to eliminate confusing references in a domain where types and
constructor-like values naturally share names.

### 6.2 Binding times

| Phase | What is bound |
|---|---|
| **Language-design time** | The primitive type set (`money`, `percent`, `duration`, …), operator semantics including `split`, and the valid currency and duration units. |
| **Compile time** | The declaration site, type, and scope of every identifier, resolved by a two-pass analysis over the AST. Forward references within a top-level scope are permitted, so a `paywall` may reference a `plan` declared later in the file. The type checker resolves all types before execution; there is no dynamic casting. |
| **Run time** | Values. A parameter's value is bound at the call site. The `region` a paywall is evaluated against is supplied by the host environment. The numeric result of a `split` is computed at run time, since deterministic rounding depends on the operand's runtime currency. |

### 6.3 Static scoping

PayFlow uses **static (lexical) scoping** exclusively. Name resolution walks outward
through lexical scopes: innermost block → enclosing function or paywall body → global
program scope.

**Rationale.** For a billing DSL this is not a style preference but a compliance
requirement. Consider a revenue function taking a `taxRate` parameter. Under static
scoping, `taxRate` unambiguously resolves to the formal parameter in the function
header. Under dynamic scoping it would resolve against whatever bindings happened to
be live on the caller's stack, so the same function called from two places could
silently apply two different tax rates. That turns financial compliance into an
unpredictable variable. Per Sebesta §5.5.4, static scoping buys readability and
modularity. The accepted cost is verbosity, since contextual data like `region` must
be passed explicitly.

### 6.4 Lifetime

PayFlow has two storage classes and deliberately omits explicit-heap-dynamic storage:
there is no `new` operator and no user-visible reference type.

- **Static lifetime** for all top-level declarations: record types, plan values, paywall
  declarations, and function definitions. Bound at program load, they persist for the
  whole execution, mirroring the reality of a static billing configuration.

- **Stack-dynamic lifetime** for function parameters. Each
  invocation allocates a fresh activation record, deallocated on exit.

**Rationale.** Removing heap allocation removes whole categories of
memory-management complexity (aliasing, ownership) that have no justification in this
domain. PayFlow programs compute revenue and route paywalls. They do not build or
mutate long-lived data structures.

---

## 7. Expressions and assignment

Decisions per Sebesta Ch. 7.

### Precedence and associativity

Lowest to highest binding:

| Level | Operators | Associativity |
|---|---|---|
| 1 (loosest) | `\|\|` | left |
| 2 | `&&` | left |
| 3 | `==` `!=` `<` `<=` `>` `>=` | **non-associative** (does not chain) |
| 4 | `split` | left |
| 5 | `+` `-` | left |
| 6 | `*` `/` | left |
| 7 | unary `-` `!` | right |
| 8 (tightest) | field access `.`, call `()`, `( … )` | left |

All binary operators are left-associative. `split` binds looser than the additive
operators, so `total + bonus split fee` parses as `(total + bonus) split fee`.

Comparison operators deliberately **do not chain**: `a < b < c` is a parse error with
a message suggesting `a < b && b < c`.

### Short-circuit evaluation

`&&` and `||` short-circuit left to right.

### Operand evaluation order

Left-to-right and fully specified. This guarantees that a PayFlow program behaves
reproducibly across implementations (Sebesta §1.3.3).

### Assignment

PayFlow has **no assignment expression and no assignment statement**. Functions are
pure: `show` is the only statement with an effect, and it is a type error outside a paywall. This is a
deliberate sacrifice of writability for reliability and auditability.

---

## 8. Design rationale

Five decisions, each with the trade-off accepted.

### 1. Strong typing, no implicit coercion for `money` or `percent`

For financial reliability (Sebesta §1.3.3, §6.12), PayFlow gives up writability by
prohibiting implicit coercion on its core domain types. Forcing explicit conversion
makes the author's intent visible at the point of conversion, which is exactly where a
reviewer needs to see it.

**Trade-off accepted:** more verbose arithmetic. Mixed-currency expressions require
explicit handling rather than "just working."

### 2. Name equivalence for records

Name equivalence over structural equivalence (§6.14), to prevent a catastrophic domain
error. A `Plan` and a `RefundRule` can share the exact same field structure while
representing money flowing in *opposite directions*. Structural equivalence would
silently accept a `RefundRule` wherever a `Plan` is expected.

**Trade-off accepted:** more constructor calls and more conversion boilerplate for
genuinely interchangeable shapes. The cost falls on the program's authors rather than
on its auditors, which is the correct place for it in this domain.

### 3. `split` at lower precedence than addition

Readability (§1.3.1) dictates that the domain-specific operator evaluate *after*
addition and subtraction. `total + bonus split fee` parses as
`(total + bonus) split fee`, mirroring how an auditor reads a billing pipeline: total
up the revenue, then take the cut.

**Trade-off accepted:** a reader coming from a language where the unfamiliar operator
binds tightest may guess wrong on first encounter. The grammar, not intuition, is
authoritative.

### 4. Strict left-to-right operand evaluation

Fully specified evaluation order gives reproducibility, which is reliability (§7.7).
The same program produces the same numbers on every implementation.

**Trade-off accepted:** a future optimizing compiler may not reorder operand
evaluation for register allocation (execution cost, §1.3.4). For a language whose
outputs are audited financial figures, reproducibility is worth more than the lost
optimization.

### 5. Complete removal of assignment

With no assignment operator, every PayFlow function is pure: a reviewer can reason
about a function's behaviour in total isolation, with no hidden state to trace.

**Trade-off accepted:** writability suffers acutely: there are no accumulator
variables and no imperative loops, so some computations must be expressed recursively
or via function composition. Scoping out mutable state maximizes auditability, which
is the property this domain actually pays for.

---

## 9. Changes since the submitted version

Most of these are places where the submitted specification was right and the submitted code did not follow it.
[`tests/test_promises.py`](../tests/test_promises.py) has a test for each.

| Section | The submitted code | Now |
|---|---|---|
| 2, 6.1 | Took letters and digits of any script. `9² USD` ended in a Python error | Only those of the token table |
| 4.1 | A percent above 100 was found when `split` ran | Found by the type checker. Nothing calculates with percents, so the literals are all there is to check |
| 5 | `money` in a signature meant any currency. `add(1.00 USD, 1.00 EUR)` passed the check and stopped the program | Currencies are worked out from the body |
| 5 | `p + 1.00 USD` was refused when `p` is a parameter | Accepted, and `p` is in dollars |
| 5 | `1.5 + 0.5` passed the check and stopped the program | Works |
| 5 | `7 / 2` had the type `int` and the value 3.5 | Has the type `float` |
| 5 | Records could be declared and read, but not made | `Region(code: "TR", vat: 20%)` |
| 5 | The fields of a plan were not checked | They have types, and `price` is required |
| 5 | A function without a `return` failed when it was called | Refused |
| 6.1 | The unified namespace was not enforced | Enforced |
| 6.2 | A plan could not use a function declared later, nor a record a later record | Both can |
| 7 | `show` was allowed in a function | Refused, functions are pure |
| 7 | Deep recursion ended in a Python traceback, and the number of digits depended on the thread | Fixed limits, fixed precision |

New decisions, where the submitted specification said nothing:

- A price finer than its currency is refused. It used to be rounded without a word.
- Months and days are kept apart (section 4.4). `1 month + 7 days` used to be `37 days`, 12 months were less than a year,
  and `1 month` was at most and at least 30 days without being equal to them.
- A price or a trial below zero is not shown.
- `money(USD)` in a signature, and reading a field of a plan.
