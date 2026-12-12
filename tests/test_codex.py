import json
import shutil
import tempfile
import unittest
from pathlib import Path

from config import Ctx, parse_tz
from sources.codex import scan
from sources.common import new_agent


class CodexTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.ctx = Ctx(2026, 'demo', 'Demo', parse_tz('Europe/Moscow'), home, home / 'cache', include_external=True)
        self.day = self.ctx.source_path('codex') / '2026/03/31'

    def fixtures(self):
        shutil.copytree(Path(__file__).parent / 'fixtures/codex', self.day)
        return sorted(self.day.iterdir())

    def test_empty(self):
        self.assertEqual(scan(self.ctx), new_agent())

    def test_rollouts(self):
        self.fixtures()
        a = scan(self.ctx)
        self.assertEqual(set(a), set(new_agent()))
        self.assertEqual((a['sessions'], a['subagents'], a['auto_sessions']), (1, 1, 1))
        self.assertEqual((a['calls'], a['turns']), (3, 1))
        self.assertEqual(a['tokens'], dict(input=70, cache_read=110, output=40, cache_write=0, total=220))
        self.assertEqual({k:v['output'] for k,v in a['models'].items()}, dict(alpha=20,beta=10,review=10))
        self.assertEqual(a['tools'], dict(bash=1, edit=1))
        self.assertEqual(a['days'], {'2026-04-01': dict(sessions=1, turns=1, tokens=220, tools=2)})
        self.assertEqual(a['months'], {'2026-04': dict(sessions=1, turns=1, tokens=220)})
        self.assertEqual((a['hours'][1], sum(a['hours'])), (3, 3))
        self.assertIsNone(a['cost'])
        self.assertIsNone(a['cost_source'])
        self.assertEqual(a, scan(self.ctx))

    def test_corruption_and_counter_decrease(self):
        first, resume, child = self.fixtures()
        before = scan(self.ctx)
        record = json.loads(first.read_bytes().splitlines()[4])
        record['payload']['info']['total_token_usage']['total_tokens'] = 35
        with resume.open('ab') as stream:
            stream.write(b'broken\n\xff\n' + json.dumps(record).encode() + b'\n')
        after = scan(self.ctx)
        self.assertLess(after['tokens']['total'], before['tokens']['total'])
        self.assertEqual(after['tokens']['total'], 35 + 40)
        self.assertIn('2', after['notes'][0])

    def test_discarded_payload_is_validated(self):
        main, _, _ = self.fixtures()
        with main.open('ab') as stream:
            prefix = b'{"timestamp":"2026-03-31T23:00:00Z","type":"response_item","payload":{"type":"message",'
            stream.write(prefix + b'"text":invalid}}\n')
            stream.write(prefix + b'"text":"\xff"}}\n')
        self.assertIn('Skipped malformed Codex records: 2', scan(self.ctx)['notes'])

    def test_duplicate_from_another_thread_updates_the_baseline(self):
        main, _, child = self.fixtures()
        records = [json.loads(line) for line in child.read_bytes().splitlines()]
        del records[0]['payload']['subagent_history_start_ordinal']
        child.write_text(''.join(json.dumps(row) + '\n' for row in records))
        before = scan(self.ctx)
        self.assertEqual(before['tokens']['total'], 220)
        self.assertEqual(before['models']['review']['cache_read'], 20)

        # Remove the original usage from both main segments. The cached child
        # can now claim the shared event and must recompute its aggregate.
        for path in (main, sorted(self.day.iterdir())[1]):
            rows = [json.loads(line) for line in path.read_bytes().splitlines()]
            rows = [r for r in rows if not (r['payload'].get('type') == 'token_count'
                                            and r['payload'].get('turn_id') == 'a')]
            path.write_text(''.join(json.dumps(r) + '\n' for r in rows))
        warm = scan(self.ctx)
        self.ctx.refresh = True
        self.assertEqual(warm, scan(self.ctx))
        self.assertEqual(warm['models']['alpha']['input'], 20)
