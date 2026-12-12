import json
from datetime import timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from config import Ctx
from sources.omp import scan


class OmpTest(unittest.TestCase):
    def test_journals(self):
        with TemporaryDirectory() as home:
            ctx = Ctx(2026, '', '', timezone(timedelta(hours=3)), Path(home), include_external=True)
            self.assertFalse(scan(ctx)['present'])
            root = ctx.source_path('omp') / 'sessions' / 'project'
            child = root / 'sample'
            child.mkdir(parents=True)
            fixtures = Path(__file__).parent / 'fixtures' / 'omp'
            journal = (fixtures / 'session.jsonl').read_bytes()
            (root / 'sample.jsonl').write_bytes(journal + journal.splitlines(True)[2])
            (child / 'changes.jsonl').write_bytes((fixtures / 'changes.jsonl').read_bytes())
            service = journal.splitlines(True)[4]
            (child / 'worker.jsonl').write_bytes(service)
            (root / 'auto.jsonl').write_bytes(service)
            a = scan(ctx)
            self.assertEqual((a['sessions'], a['auto_sessions'], a['subagents'], a['turns']), (2, 1, 1, 1))
            self.assertEqual((a['calls'], a['service_calls'], a['tokens']['total']), (1, 3, 14))
            self.assertAlmostEqual(a['cost'], 0.5)
            self.assertEqual(a['models']['m']['calls'], 4)
            self.assertEqual((a['tools'], a['tool_errors']), ({'read': 1}, 1))
            self.assertEqual(a['changes'], dict(edits=2, files=1, added=2, deleted=3))
            self.assertEqual((a['hours'][1], sum(a['hours']), a['first']), (1, 2, '2026-01-01'))
            self.assertTrue(a['notes'])

    def test_automation_by_slug_or_first_prompt(self):
        with TemporaryDirectory() as home:
            ctx = Ctx(2026, '', '', timezone.utc, Path(home), include_external=True)
            root = ctx.source_path('omp') / 'sessions'
            manual = 'Проверь изменения'
            cases = [
                ('example-wt-review', manual),
                ('example-factory', manual),
                ('factory', manual),
                ('review', [{'type': 'text', 'text': 'Используй скилл review'}]),
                ('build', 'Прочитай task.md'),
                ('ordinary', manual),
            ]
            for slug, first_prompt in cases:
                directory = root / slug
                directory.mkdir(parents=True)
                with (directory / 'run.jsonl').open('w') as stream:
                    for prompt in (first_prompt, 'Теперь открой task.md'):
                        event = {'type': 'message', 'timestamp': '2026-03-01T10:00:00Z',
                                 'message': {'role': 'user', 'attribution': 'user', 'content': prompt}}
                        print(json.dumps(event), file=stream)
            a = scan(ctx)
            self.assertEqual((a['sessions'], a['auto_sessions'], a['turns']), (6, 5, 2))
            self.assertEqual(a['days']['2026-03-01']['turns'], 2)
            self.assertEqual(a['months']['2026-03']['turns'], 2)
            self.assertEqual(sum(a['hours']), 2)
