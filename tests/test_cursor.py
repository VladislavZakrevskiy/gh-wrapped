from datetime import timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from config import Ctx
from sources.cursor import scan


class CursorTest(unittest.TestCase):
    def test_database(self):
        with TemporaryDirectory() as home:
            ctx = Ctx(2026, '', '', timezone.utc, Path(home), include_external=True)
            self.assertFalse(scan(ctx)['present'])
            path = ctx.source_path('cursor')
            path.parent.mkdir(parents=True)
            db = sqlite3.connect(path)
            db.executescript((Path(__file__).parent / 'fixtures/cursor/commits.sql').read_text())
            db.close()
            a = scan(ctx)
            self.assertTrue(a['present'])
            self.assertEqual(a['notes'], ['Commits: 2', 'Mean v2AiPercentage: 50.00%'])
            self.assertEqual((a['sessions'], a['turns'], a['tokens']['total'], a['cost']), (0, 0, 0, None))
            self.assertEqual(a['changes']['added'], 8)
            ctx.year = 2024
            self.assertFalse(scan(ctx)['present'])
