import os
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from tools import files


class ReadRootsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.docs = Path(self.tmp.name) / "Documentos"
        self.docs.mkdir()
        (self.docs / "nota.txt").write_text("conteúdo visível\n", encoding="utf-8")
        (self.docs / ".env").write_text("SEGREDO=nao-ler\n", encoding="utf-8")
        self.old = os.environ.get(files.READ_ROOTS_ENV)
        os.environ[files.READ_ROOTS_ENV] = f"documentos={self.docs}"

    def tearDown(self):
        if self.old is None:
            os.environ.pop(files.READ_ROOTS_ENV, None)
        else:
            os.environ[files.READ_ROOTS_ENV] = self.old
        self.tmp.cleanup()

    def test_list_read_grep_in_read_root(self):
        names = [item["name"] for item in files.list_directory("documentos")]
        self.assertIn("nota.txt", names)
        self.assertNotIn(".env", names)
        self.assertEqual(files.read_file("documentos/nota.txt"), "conteúdo visível\n")
        results = files.grep_files("visível", "documentos")
        self.assertEqual(results[0]["file"], "documentos/nota.txt")

    def test_sensitive_blocked(self):
        with self.assertRaises(PermissionError):
            files.read_file("documentos/.env")
        self.assertEqual(files.grep_files("nao-ler", "documentos"), [])

    def test_write_blocked_in_read_root(self):
        with self.assertRaises(PermissionError):
            files.write_file("documentos/novo.txt", "x")
        with self.assertRaises(PermissionError):
            files.update_file("documentos/nota.txt", "x")

    def test_traversal_blocked(self):
        with self.assertRaises(PermissionError):
            files.read_file("documentos/../nota.txt")


if __name__ == "__main__":
    unittest.main()
