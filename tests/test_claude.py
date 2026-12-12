from datetime import timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from config import Ctx
from sources.claude import scan


class ClaudeTest(unittest.TestCase):
    def test_transcripts(self):
        with TemporaryDirectory() as home:
            ctx = Ctx(2026, '', '', timezone.utc, Path(home), include_external=True)
            self.assertFalse(scan(ctx)['present'])
            root = ctx.source_path('claude') / 'project'
            sub = root / 'subagents'
            sub.mkdir(parents=True)
            log = (Path(__file__).parent / 'fixtures/claude/session.jsonl').read_bytes()
            (root / '12345678-1234-1234-1234-123456789abc.jsonl').write_bytes(log + log.splitlines(True)[2])
            (sub / 'agent-test.jsonl').write_bytes(log.splitlines(True)[0])
            a = scan(ctx)
            self.assertEqual((a['sessions'], a['subagents'], a['turns'], a['calls']), (1, 1, 1, 1))
            self.assertEqual((a['cost'], a['cost_source'], a['tools']), (3, 'claude', {'edit': 1}))
            self.assertEqual(a['tokens'], dict(input=2, output=4, cache_read=9, cache_write=3, total=18))
            self.assertTrue(a['notes'])
