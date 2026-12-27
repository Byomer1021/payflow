"""What README.md shows is what happens."""

import json
import re
import shlex
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from compare_versions import table  # noqa: E402

README = (ROOT / "README.md").read_text(encoding="utf-8")


class TestReadme(unittest.TestCase):

    def test_commands_print_what_is_shown(self):
        ran = 0
        for block in re.findall(r"```console\n(.*?)```", README, re.S):
            for step in re.split(r"^\$ ", block, flags=re.M)[1:]:
                command, _, expected = step.partition("\n")
                name, *arguments = shlex.split(command)
                if "unittest" in arguments:
                    continue
                self.assertEqual(name, "python")
                with self.subTest(command):
                    done = subprocess.run([sys.executable, "-X", "utf8", *arguments], cwd=ROOT,
                                          capture_output=True, encoding="utf-8")
                    self.assertEqual((done.stdout + done.stderr).strip(), expected.strip())
                    ran += 1
        self.assertGreaterEqual(ran, 10)

    def test_comparison_table(self):
        report = json.loads((ROOT / "results" / "compare.json").read_text(encoding="utf-8"))
        self.assertIn("\n".join(table(report)), README)
        self.assertEqual(report["v2"]["accepted_and_went_wrong"], 0)

    def test_number_of_tests(self):
        said = int(re.search(r"<!-- tests -->(\d+)<!-- /tests -->", README).group(1))
        found = unittest.TestLoader().discover(str(ROOT / "tests")).countTestCases()
        self.assertEqual(said, found)


if __name__ == "__main__":
    unittest.main()
