"""The command line, and that every example does what its comments say."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def payflow(*args):
    done = subprocess.run([sys.executable, str(ROOT / "src" / "payflow.py"), *map(str, args)],
                          capture_output=True, encoding="utf-8",
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return done.returncode, done.stdout.strip(), done.stderr.strip()


class TestCommandLine(unittest.TestCase):

    def file(self, content: bytes) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "program.pf"
        path.write_bytes(content)
        return path

    def test_regions(self):
        regional = ROOT / "examples" / "02_regional.pf"
        for region, price in (("US", "9.99 USD with trial 7 days"),
                              ("EU", "8.99 EUR with trial 14 days"),
                              ("TR", "199.00 TRY with trial 7 days")):
            self.assertEqual(payflow(regional, "--region", region),
                             (0, f"SHOWING Plan Pro at {price}", ""))

    def test_signatures(self):
        self.assertEqual(payflow(ROOT / "examples" / "06_currencies.pf", "--signatures"), (0, "\n".join((
            "fn total(net: money(a), tax: money(a)) -> money(a)",
            "fn withFee(price: money(USD)) -> money(USD)",
            "fn cheaper(x: money(a), y: money(a)) -> money(a)")), ""))

    def test_every_valid_example_runs(self):
        examples = sorted((ROOT / "examples").glob("*.pf"))
        self.assertGreaterEqual(len(examples), 7)
        for path in examples:
            with self.subTest(path.name):
                code, out, err = payflow(path)
                self.assertEqual((code, err), (0, ""))
                self.assertIn("SHOWING Plan", out)

    def test_every_broken_example_is_refused_with_its_line(self):
        examples = sorted((ROOT / "examples" / "errors").glob("*.pf"))
        self.assertGreaterEqual(len(examples), 8)
        for path in examples:
            with self.subTest(path.name):
                code, out, err = payflow(path)
                self.assertEqual((code, out), (1, ""))
                self.assertRegex(err, r"^(Lex|Parse|Type) error at line \d+: ")

    def test_all_type_errors_at_once(self):
        path = self.file(b"plan P { pirce: 1 USD; }\nfn f() -> int { return y; }\n")
        code, _, err = payflow(path)
        self.assertEqual(code, 1)
        self.assertEqual([line[:20] for line in err.splitlines()],
                         ["Type error at line 1", "Type error at line 1", "Type error at line 2"])

    def test_source_files_are_utf8(self):
        source = "// ücretsiz deneme\nplan P { price: 1 USD; }\npaywall W { default { show P; } }"
        self.assertEqual(payflow(self.file(source.encode("utf-8")))[0], 0)
        self.assertEqual(payflow(self.file(source.encode("utf-8-sig")))[0], 0)
        code, _, err = payflow(self.file(source.encode("cp1254")))
        self.assertEqual(code, 2)
        self.assertIn("not a UTF-8", err)

    def test_usage_errors(self):
        self.assertEqual(payflow("--nope")[0], 2)
        self.assertEqual(payflow("no-such-file.pf")[0], 2)
        self.assertEqual(payflow("--help")[0], 0)


if __name__ == "__main__":
    unittest.main()
