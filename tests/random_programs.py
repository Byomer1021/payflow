"""
Random PayFlow programs.

`write(seed)` gives the source of one program.  Expressions are built from the
type that is wanted, so most programs make sense, and now and then (`slip`) a
value of some other type is put in, a `return` is forgotten or a currency does
not match.  That mix is the point: the type checker has to tell the two kinds
apart, and tests/test_soundness.py runs what it lets through.
"""

import random

CURRENCIES = ("USD", "EUR", "TRY", "GBP", "JPY")
REGIONS = ("US", "EU", "TR", "JP", "")
UNITS = ("day", "days", "week", "weeks", "month", "months", "year", "years")
PLAIN = ("int", "float", "bool", "string", "percent", "duration", "money")


class _Writer:
    def __init__(self, seed: int, slip: float, foreign: float, submitted: bool, recursion: bool):
        self.r = random.Random(seed)
        self.slip = slip                    # chance of a mistake, at every expression
        self.foreign = foreign              # chance that an amount is in another currency
        self.submitted = submitted          # only what the course version can parse
        self.recursion = recursion
        self.home = self.r.choice(CURRENCIES)
        self.fns = []                       # (name, parameter types, result type)
        self.plans = []                     # (name, fields)
        self.records = {}                   # name -> {field: type}
        self.in_body = False

    # -- helpers -------------------------------------------------------------

    def chance(self, p: float) -> bool:
        return self.r.random() < p

    def slipped(self) -> bool:
        return self.slip > 0 and self.chance(self.slip)

    def types(self):
        return PLAIN + ("money",) * 5 + tuple(self.records)

    # -- expressions ---------------------------------------------------------

    def expr(self, t: str, env: dict, depth: int) -> str:
        if self.slipped():
            t = self.r.choice([x for x in PLAIN if x != t])
        options = [n for n, vt in env.items() if vt == t]
        # Reading a name keeps functions open to every currency, a literal
        # ties them to one.  So names are preferred where there are some.
        if options and self.chance(0.6 if depth else 0.8):
            return self.r.choice(options)
        if depth <= 0:
            return self.literal(t)
        callable_ = [f for f in self.fns if f[2] == t]
        if callable_ and self.chance(0.3):
            name, params, _ = self.r.choice(callable_)
            args = [self.expr(p, env, depth - 1) for p in params]
            if self.slipped() and args:
                args.pop()
            return f"{name}({', '.join(args)})"
        fields = [(n, f) for n, ft in env.items() if ft in self.records
                  for f, x in self.records[ft].items() if x == t]
        if fields and self.chance(0.5):
            return "{}.{}".format(*self.r.choice(fields))
        plan_fields = [(n, f) for n, fs in self.plans for f, x in fs.items() if x == t]
        if plan_fields and not self.submitted and self.chance(0.2):
            return "{}.{}".format(*self.r.choice(plan_fields))
        return getattr(self, "make_" + t, self.make_record)(env, depth - 1, t)

    def literal(self, t: str) -> str:
        r = self.r
        if t == "int":      return str(r.choice((0, 1, 2, 3, 5, 12, 100)))
        if t == "float":    return r.choice(("0.5", "1.5", "2.0", "0.1", "12.25", "0.0"))
        if t == "bool":     return r.choice(("true", "false"))
        if t == "string":   return '"' + r.choice(REGIONS) + '"'
        if t == "percent":  return ("130%" if self.slipped() else
                                    r.choice(("0%", "3%", "8.5%", "18%", "30%", "100%")))
        if t == "duration": return f"{r.choice((0, 1, 2, 7, 14, 30))} {r.choice(UNITS)}"
        if t == "money":
            code = r.choice(CURRENCIES) if self.chance(self.foreign) else self.home
            whole = r.choice(("0", "1", "5", "199", "1000"))
            cents = r.choice(("", ".00") if code == "JPY" else ("", ".00", ".99", ".5"))
            if self.slipped():
                cents = ".999"
            return f"{whole}{cents} {code}"
        return self.make_record({}, 0, t)

    def pair(self, a: str, op: str, b: str, env: dict, depth: int) -> str:
        return f"({self.expr(a, env, depth)} {op} {self.expr(b, env, depth)})"

    def number(self) -> str:
        return self.r.choice(("int", "int", "float"))

    def make_int(self, env, d, t):
        if self.chance(0.1):
            return f"(-{self.expr('int', env, d)})"
        return self.pair("int", self.r.choice("+-*"), "int", env, d)

    def make_float(self, env, d, t):
        if self.chance(0.4):
            return self.pair(self.number(), "/", self.number(), env, d)
        a, b = self.r.sample(("float", self.number()), 2)
        return self.pair(a, self.r.choice("+-*/"), b, env, d)

    def make_bool(self, env, d, t):
        kind = self.r.randrange(5)
        if kind == 0:
            return self.pair("bool", self.r.choice(("&&", "||")), "bool", env, d)
        if kind == 1:
            return f"(!{self.expr('bool', env, d)})"
        if kind == 2:
            return self.pair(self.number(), self.r.choice(("<", "<=", ">", ">=", "==", "!=")),
                             self.number(), env, d)
        if kind == 3:
            x = self.r.choice(("money", "duration"))
            return self.pair(x, self.r.choice(("<", "<=", ">", ">=", "==", "!=")), x, env, d)
        x = self.r.choice(self.types())
        return self.pair(x, self.r.choice(("==", "!=")), x, env, d)

    def make_string(self, env, d, t):
        return self.literal("string")

    def make_percent(self, env, d, t):
        return self.literal("percent")

    def make_duration(self, env, d, t):
        return self.pair("duration", self.r.choice("+-"), "duration", env, d)

    def make_money(self, env, d, t):
        kind = self.r.randrange(8)
        if kind < 3:
            return self.pair("money", self.r.choice("+-"), "money", env, d)
        if kind < 5:
            return self.pair("money", "split", "percent", env, d)
        if kind == 5:
            return self.pair("money", "*", self.number(), env, d)
        if kind == 6:
            return self.pair(self.number(), "*", "money", env, d)
        return self.pair("money", "/", self.number(), env, d)

    def make_record(self, env, d, t):
        fields = list(self.records[t].items())
        self.r.shuffle(fields)
        if self.slipped():
            fields.pop()
        return f"{t}({', '.join(f'{f}: {self.expr(x, env, d)}' for f, x in fields)})"

    # -- declarations --------------------------------------------------------

    def record(self, i: int) -> str:
        # Only earlier records inside this one, so none contains itself.
        kinds = PLAIN + ("money", "money") + tuple(self.records)
        fields = {f"f{k}": self.r.choice(kinds) for k in range(self.r.randint(1, 3))}
        self.records[f"R{i}"] = fields
        return f"record R{i} {{ {' '.join(f'{n}: {t};' for n, t in fields.items())} }}"

    def plan(self, i: int) -> str:
        lines, fields = [], {}
        if not self.slipped():
            fields["price"] = "money"
        for name, t in (("period", "duration"), ("trial", "duration"), ("tier", "int")):
            if self.chance(0.5):
                fields[name] = t
        for name, t in fields.items():
            lines.append(f"{name}: {self.expr(t, {}, 1)};")
        self.plans.append((f"P{i}", fields))
        return f"plan P{i} {{ {' '.join(lines) or 'tier: 1;'} }}"

    def function(self, i: int) -> str:
        params = {f"x{k}": self.r.choice(self.types()) for k in range(self.r.randint(0, 3))}
        ret = self.r.choice(self.types())
        me = (f"f{i}", list(params.values()), ret)
        if self.recursion and self.chance(0.15):
            self.fns.append(me)
            body = self.returning(params, ret, 2, "  ")
        else:
            body = self.returning(params, ret, 2, "  ")
            self.fns.append(me)
        head = ", ".join(f"{n}: {t}" for n, t in params.items())
        return f"fn f{i}({head}) -> {ret} {{\n{body}}}"

    def returning(self, env: dict, ret: str, depth: int, pad: str) -> str:
        """Statements that end in a `return` on every way, unless one slips."""
        text = ""
        if self.chance(0.1):
            text += f"{pad}{self.expr(self.r.choice(self.types()), env, 1)};\n"
        if depth and self.chance(0.35):
            cond = self.expr("bool", env, 2)
            then = self.returning(env, ret, depth - 1, pad + "  ")
            text += f"{pad}if ({cond}) {{\n{then}{pad}}}"
            if self.chance(0.5):
                other = self.returning(env, ret, depth - 1, pad + "  ")
                return text + f" else {{\n{other}{pad}}}\n"
            text += "\n"
        if self.slipped():
            return text
        return text + f"{pad}return {self.expr(ret, env, 3)};\n"

    def shows(self, env: dict, depth: int, pad: str) -> str:
        text = ""
        for _ in range(self.r.randint(1, 2)):
            if depth and self.chance(0.2):
                inner = self.shows(env, depth - 1, pad + "  ")
                text += f"{pad}if ({self.expr('bool', env, 2)}) {{\n{inner}{pad}}}\n"
                continue
            at = f" at {self.expr('money', env, 3)}" if self.chance(0.7) else ""
            trial = f" with trial {self.expr('duration', env, 1)}" if self.chance(0.4) else ""
            text += f"{pad}show {self.r.choice(self.plans)[0]}{at}{trial};\n"
        return text

    def paywall(self) -> str:
        env = {"region": "string"}
        text = "paywall W {\n"
        for _ in range(self.r.randint(0, 3)):
            cond = (f'region == "{self.r.choice(REGIONS)}"' if self.chance(0.7)
                    else self.expr("bool", env, 2))
            text += f"  when {cond} {{\n{self.shows(env, 1, '    ')}  }}\n"
        return text + f"  default {{\n{self.shows(env, 1, '    ')}  }}\n}}"

    def program(self) -> str:
        parts = []
        if not self.submitted:
            parts += [self.record(i) for i in range(self.r.randint(0, 2))]
        parts += [self.function(i) for i in range(self.r.randint(0, 2))]
        parts += [self.plan(i) for i in range(self.r.randint(1, 2))]
        parts += [self.function(i) for i in range(2, 2 + self.r.randint(1, 3))]
        paywall = self.paywall()
        if not self.submitted:
            self.r.shuffle(parts)           # declarations may come in any order
        return "\n".join(parts + [paywall]) + "\n"


def write(seed: int, slip: float = 0.005, foreign: float = 0.04, submitted: bool = False,
          recursion: bool = True) -> str:
    return _Writer(seed, slip, foreign, submitted, recursion).program()


if __name__ == "__main__":
    import sys
    print(write(int(sys.argv[1]) if len(sys.argv) > 1 else 0))
