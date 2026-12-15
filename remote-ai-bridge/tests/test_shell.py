import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from tools.shell import run_command


class ShellTest(unittest.TestCase):
    def test_echo(self):
        result = run_command("echo ponte-ok")
        self.assertEqual(result["exit_code"], 0)
        self.assertIn("ponte-ok", result["stdout"])
        self.assertFalse(result["timed_out"])

    def test_empty_rejected(self):
        with self.assertRaises(ValueError):
            run_command("   ")


if __name__ == "__main__":
    unittest.main()
