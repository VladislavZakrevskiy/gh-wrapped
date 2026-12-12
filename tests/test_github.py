import json
import tempfile
import unittest
from datetime import timezone
from pathlib import Path
from unittest.mock import patch

import compute
import wrapped
from config import Ctx
from sources import github

DATE = '2026-03-01T10:00:00Z'


def connection(*nodes):
    return {'nodes': list(nodes), 'pageInfo': {'hasNextPage': False}}


class GitHubTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ctx = Ctx(2026, 'user', 'Owner', timezone.utc, data_dir=Path(temp.name),
                       enabled={key: False for key, _, _ in wrapped.SOURCES})

    def test_graphql_pagination(self):
        first = {'nodes': [{'id': 1}], 'pageInfo': {'hasNextPage': True, 'endCursor': 'next'}}
        with patch.object(github, 'api', side_effect=[
            {'node': {'files': first}}, {'node': {'files': connection({'id': 2})}}
        ]) as api:
            files = list(github.pages('PullRequest', 'files', '', 'id', id='pr'))
        self.assertEqual(files, [{'id': 1}, {'id': 2}])
        self.assertEqual(api.call_args.kwargs['cursor'], 'next')
        query = api.call_args.args[0]
        self.assertEqual(query.count('{'), query.count('}'))

    def test_collector_without_agents_and_private_export(self):
        repository = dict(id='repo', nameWithOwner='private/repo-marker', visibility='PRIVATE')
        review = dict(author={'login':'private-reviewer','__typename':'User'}, submittedAt=DATE, state='APPROVED')
        pr = dict(id='pr', repository=repository, createdAt='2025-12-20T01:00:00Z',
                  updatedAt=DATE, mergedAt=DATE, closedAt=DATE, mergedBy={'login':'user'},
                  additions=34, deletions=52, changedFiles=3, files=None,
                  reviews=connection(review), reviewThreads=connection(), commits=connection(),
                  body='🤖 Generated with [Claude Code](https://example.org)')
        other = dict(id='other', author=review['author'], repository=repository,
                     reviews=connection(review, dict(review, state='COMMENTED')))
        def fake_api(query, **variables):
            self.assertEqual(query.count('{'), query.count('}'))
            if 'contributionCalendar' in query:
                return {'viewer': {'contributionsCollection': dict(
                    contributionCalendar={'weeks':[]}, totalCommitContributions=10,
                    totalRepositoriesWithContributedCommits=1, restrictedContributionsCount=0)}}
            if 'pullRequestReviewContributions' in query:
                return {'viewer': {'contributionsCollection': {'pullRequestReviewContributions':
                    connection({'pullRequest': other})}}}
            for field in ('pullRequests','issues','starredRepositories','repositories'):
                if field+'(' in query:
                    batch = connection(pr,pr) if field == 'pullRequests' else connection()
                    batch['edges'] = []
                    return {'viewer': {field: batch}}
            self.fail(query)
        runtime = {}
        with patch.object(github,'api',side_effect=fake_api), patch.object(github,'commit_history',return_value=[]):
            wrapped.run_collect(self.ctx, wrapped.Progress(), runtime=runtime)
        g = runtime['data']['github']
        self.assertEqual((g['opened'], g['merged'], g['ai'], g['solo']), (0,1,1,0))
        self.assertEqual((g['reviews'],g['reviewed'],g['approvals']), (2,1,1))
        self.assertEqual(g['mutual'], [['private-reviewer',1,1]])
        self.assertEqual(g['projects'], [['private/repo-marker',1,True]])
        self.assertEqual(g['hours'][10], 3)
        self.assertEqual((g['files'],g['added'],g['removed']), (0,0,0))
        out = self.ctx.data_dir/'public.html'
        wrapped.export_html(self.ctx,out)
        for marker in ('private/repo-marker','private-reviewer','Generated with [Claude Code]'):
            self.assertNotIn(marker,out.read_text())

    def test_resume_and_partial(self):
        with patch.object(github,'commits',return_value={}), patch.object(github,'calendar',return_value={'commits':5}), \
             patch.object(github,'received',return_value={'received':3}), \
             patch.object(github,'development',side_effect=RuntimeError('test')):
            state = {}
            wrapped.run_collect(self.ctx,wrapped.Progress(),runtime=state)
            self.assertTrue(state['data']['partial'])
        with patch.object(github,'calendar') as calendar, \
             patch.object(github,'development',return_value={'merged':1}):
            wrapped.run_collect(self.ctx,wrapped.Progress(),runtime=state)
            calendar.assert_not_called()
            self.assertFalse(state['data']['partial'])
            self.assertEqual(state['data']['github']['commits'],5)

    def test_commits_across_branches_without_pr(self):
        repo = dict(id='one', nameWithOwner='owner/private', isEmpty=False, isFork=False,
                    pushedAt=DATE, visibility='PRIVATE')
        base = dict(oid='a', committedDate=DATE, additions=12, deletions=5,
                    changedFilesIfAvailable=2)
        direct = dict(base, oid='b', changedFilesIfAvailable=1)
        merge = dict(base, oid='c', changedFilesIfAvailable=1)
        old = dict(base, oid='d', committedDate='2025-12-31T23:59:59Z')
        def fake_api(query, **variables):
            self.assertEqual(query.count('{'), query.count('}'))
            if 'refs(' in query:
                self.assertIn('author:{id:"me"}',query)
                self.assertIn('refs/heads/',query)
                return {'node':{'refs':connection(
                    {'target':{'history':connection(old,base,merge)}},
                    {'target':{'history':connection(base,direct)}})}}
            for field in ('repositories','repositoriesContributedTo'):
                if field+'(' in query:
                    return {'viewer':{field:connection(repo)}}
            return {'viewer':{'id':'me'}}
        with patch.object(github,'api',side_effect=fake_api), patch.object(
                github,'run_gh',side_effect=['["app.py"]\n["src/main.ts"]\n','["merge.go"]\n','["app.py"]\n']) as gh:
            stats = github.commits(self.ctx)
            self.assertEqual(stats,github.commits(self.ctx))
            self.assertEqual(gh.call_count,3)
            self.assertIn('--paginate',gh.call_args.args[0])
        self.assertEqual(stats['commits'],3)
        self.assertEqual((stats['files'],stats['touches']), (3,4))
        self.assertEqual((stats['added'],stats['removed']), (36,15))
        self.assertEqual(dict(stats['languages']), {'Python':1,'TypeScript':1,'Go':1})
        self.assertFalse(stats['truncated'])
        self.assertEqual(stats['commitDays'],[['owner/private',['2026-03-01'],True]])
        self.assertEqual(stats['commitHours'][10],3)

    def test_missing_files_are_reported(self):
        commit = dict(oid='large', changedFilesIfAvailable=3001, additions=32, deletions=0)
        repo = dict(id='one', nameWithOwner='owner/repo', visibility='PUBLIC')
        with patch.object(github,'commit_history',return_value=[(repo, github.instant(DATE), commit)]), \
             patch.object(github,'run_gh',return_value='["README.md"]'):
            self.assertTrue(github.commits(self.ctx)['truncated'])

    def test_parallelism(self):
        t = github.instant(DATE).timestamp()
        timing = compute.parallelism([(t,t+20),(t+5,t+15),(t+10,t+12)],2026,'UTC')
        self.assertEqual([timing[k] for k in ('total','elapsed','overlap','peak')], [32,20,10,3])

    def test_external_scope_and_failed_scan(self):
        self.ctx.enabled['pi'] = True
        self.ctx.include_external = True
        with patch.object(github,'commits',return_value={}), patch.object(github, 'calendar', return_value={'commits': 1}) as calendar, \
             patch.object(github, 'development', return_value={}), \
             patch.object(github, 'received', return_value={}), \
             patch('collect.extra.messages', side_effect=[OSError(), [], []]) as messages:
            state = {}
            wrapped.run_collect(self.ctx, wrapped.Progress(), runtime=state)
            self.assertTrue(state['data']['partial'])
            wrapped.run_collect(self.ctx, wrapped.Progress(), runtime=state)
            self.assertFalse(state['data']['partial'])
            self.assertEqual(messages.call_count, 2)
            self.ctx.include_external = False
            with self.assertRaises(SystemExit):
                wrapped.export_html(self.ctx, self.ctx.data_dir/'wrong.html')
            wrapped.run_collect(self.ctx, wrapped.Progress(), runtime=state)
            self.assertEqual(messages.call_count, 3)
            self.assertEqual(calendar.call_count, 2)

    def test_empty_gh_cli(self):
        with patch('subprocess.run',side_effect=FileNotFoundError()):
            with self.assertRaisesRegex(RuntimeError,'gh auth login'):
                github.identity()
