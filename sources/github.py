"""Authenticated, read-only GitHub queries. Keep only aggregates between runs."""
import hashlib
import json
import sqlite3
from contextlib import closing
import re
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median


def run_gh(args, payload=None):
    try:
        result = subprocess.run(
            ['gh', 'api', '--hostname', 'github.com', *args],
            input=payload,
            text=True, capture_output=True, timeout=90)
    except FileNotFoundError:
        raise RuntimeError('Установи GitHub CLI и выполни gh auth login') from None
    except subprocess.TimeoutExpired:
        raise RuntimeError('GitHub не ответил за 90 секунд') from None
    if result.returncode:
        if 'rate limit' in result.stderr.lower():
            raise RuntimeError('Исчерпан лимит GitHub. Повтори сбор позже.')
        raise RuntimeError('GitHub недоступен. Проверь сеть и gh auth status.')
    return result.stdout


def api(query, **variables):
    payload = json.loads(run_gh(['graphql', '--input', '-'],
                                json.dumps({'query': query, 'variables': variables})))
    if payload.get('errors') or not payload.get('data'):
        raise RuntimeError('GitHub вернул неполные данные. Проверь доступ к репозиториям.')
    data = payload['data']
    budget = data.get('rateLimit')
    if budget and budget['remaining'] < 10:
        raise RuntimeError('Мало запросов GitHub. Лимит обновится ' + budget['resetAt'])
    return data


def identity():
    return api('query { viewer { login name createdAt } }')['viewer']


def pages(parent, field, args, selection, *, key='nodes', **variables):
    """Page one connection independently, including nested review lists."""
    if parent == 'viewer':
        root = 'viewer'
        declaration = ''
    else:
        root = 'node(id:$id) { ... on ' + parent
        declaration = ', $id:ID!'
    query = ('query($cursor:String' + declaration + '){rateLimit{remaining resetAt}' + root + '{' + field +
             '(first:50, after:$cursor' + args + '){pageInfo{hasNextPage endCursor} ' +
             key + '{' + selection + '}}}}' + ('}' if declaration else ''))
    cursor = None
    while True:
        obj = api(query, cursor=cursor, **variables)['node' if declaration else 'viewer']
        connection = obj[field]
        if not connection:
            return
        yield from filter(None, connection[key])
        info = connection['pageInfo']
        if not info['hasNextPage']:
            return
        if not info['endCursor'] or cursor == info['endCursor']:
            raise RuntimeError('GitHub не вернул следующую страницу')
        cursor = info['endCursor']


def instant(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def period(ctx):
    start = datetime(ctx.year, 1, 1, tzinfo=ctx.tz)
    end = start.replace(year=ctx.year + 1)
    return start, end


def calendar(ctx):
    start, end = period(ctx)
    query = """query($start:DateTime!, $end:DateTime!){
      viewer { contributionsCollection(from:$start,to:$end){
        totalCommitContributions totalRepositoriesWithContributedCommits
        restrictedContributionsCount
        contributionCalendar {weeks {contributionDays {date contributionCount}}}
      }}
    }"""
    data = api(query, start=start.isoformat(), end=(end-timedelta(seconds=1)).isoformat())
    c = data['viewer']['contributionsCollection']
    days = {day['date']: day['contributionCount']
            for week in c['contributionCalendar']['weeks'] for day in week['contributionDays']
            if day['date'].startswith(str(ctx.year)) and day['contributionCount']}
    return dict(profileCommits=c['totalCommitContributions'], days=days,
                profileRepos=c['totalRepositoriesWithContributedCommits'],
                restricted=c['restrictedContributionsCount'])


REPO = 'repository {id nameWithOwner visibility}'
ORDER = ', orderBy:{field:UPDATED_AT,direction:DESC}'
MARKER = re.compile(r'(?im)^\s*(?:🤖\s*)?(?:generated with\s+\[?|co-authored-by:\s*)(?:claude|codex|copilot|cursor|gemini)\b')
LANG = {'.py':'Python', '.js':'JavaScript', '.jsx':'JavaScript', '.ts':'TypeScript',
        '.tsx':'TypeScript', '.go':'Go', '.rs':'Rust', '.java':'Java', '.kt':'Kotlin',
        '.swift':'Swift', '.cpp':'C++', '.cc':'C++', '.cs':'C#', '.c':'C', '.rb':'Ruby',
        '.php':'PHP', '.html':'HTML', '.css':'CSS', '.vue':'Vue', '.sql':'SQL'}


def commit_history(ctx):
    start, end = period(ctx)
    viewer = api('query { viewer { id } }')['viewer']['id']
    args = (', author:{id:' + json.dumps(viewer) + '}, since:"' + start.isoformat() +
            '", until:"' + (end-timedelta(seconds=1)).isoformat() + '"')
    fields = 'oid committedDate additions deletions changedFilesIfAvailable'
    target = ('target{... on Commit{id history(first:50' + args +
              '){pageInfo{hasNextPage} nodes{' + fields + '}}}}')
    repositories = {}
    for field, filters in [('repositories', ''), ('repositoriesContributedTo', ', includeUserRepositories:true')]:
        for repo in pages('viewer', field, filters, 'id nameWithOwner visibility pushedAt isEmpty isFork'):
            if not repo['isEmpty'] and (not repo['pushedAt'] or instant(repo['pushedAt']) >= start):
                repositories[repo['id']] = repo
    seen = set()
    for repo in sorted(repositories.values(), key=lambda r: r['isFork']):
        for ref in pages('Repository', 'refs', ', refPrefix:"refs/heads/"', target, id=repo['id']):
            tip = ref['target']
            history = tip['history']
            items = history['nodes']
            if history['pageInfo']['hasNextPage']:
                items = pages('Commit', 'history', args, fields, id=tip['id'])
            for item in items:
                stamp = instant(item['committedDate']).astimezone(ctx.tz)
                if start <= stamp < end and item['oid'] not in seen:
                    seen.add(item['oid'])
                    yield repo, stamp, item


def commit_files(repo, sha):
    # Filter out patches in gh. Each REST page produces one JSON line.
    output = run_gh([f'repos/{repo}/commits/{sha}?per_page=100', '--paginate',
                     '--jq', '[.files[].filename] | @json'])
    if not output.strip():
        raise RuntimeError('GitHub не вернул файлы коммита')
    return [(hashlib.sha256(path.encode()).hexdigest(), LANG.get(Path(path).suffix.lower()))
            for line in output.strip().split('\n') for path in json.loads(line)]


def commits(ctx, progress=None):
    history = list(commit_history(ctx))
    hours = [0] * 24
    projects = defaultdict(set)
    private = set()
    paths = {}
    added = removed = touches = 0
    truncated = False
    ctx.cache_dir.mkdir(parents=True, exist_ok=True)
    # SHA contents never change. Resume long scans without storing paths or patches.
    with closing(sqlite3.connect(ctx.cache_dir / 'files.sqlite3', isolation_level=None)) as cache:
        cache.execute('CREATE TABLE IF NOT EXISTS files (sha TEXT PRIMARY KEY, entries TEXT)')
        for i, (repo, stamp, item) in enumerate(history, 1):
            if progress:
                progress.step(i, len(history))
            name, sha = repo['nameWithOwner'], item['oid']
            projects[name].add(stamp.date().isoformat())
            if repo['visibility'] != 'PUBLIC':
                private.add(name)
            hours[stamp.hour] += 1
            added += item['additions']
            removed += item['deletions']
            count = item['changedFilesIfAvailable']
            if count == 0:
                continue
            row = cache.execute('SELECT entries FROM files WHERE sha=?', (sha,)).fetchone()
            if row:
                entries = json.loads(row[0])
            else:
                entries = commit_files(name, sha)
                cache.execute('INSERT INTO files VALUES (?,?)', (sha, json.dumps(entries)))
            truncated |= len(entries) < count if count is not None else len(entries) >= 3000
            touches += len(entries)
            for path, lang in entries:
                paths[repo['id'], path] = lang
    languages = Counter(lang for lang in paths.values() if lang)
    return dict(commits=len(history), repos=len(projects),
                added=added, removed=removed, touches=touches, files=len(paths),
                languages=languages.most_common(5), truncated=truncated, commitHours=hours,
                commitDays=[[name, sorted(days), name in private] for name, days in projects.items()])


def rows(obj, field, selection):
    connection = obj[field]
    if not connection:
        return []
    if connection['pageInfo']['hasNextPage']:
        return list(pages('PullRequest', field, '', selection, id=obj['id']))
    return [x for x in connection['nodes'] if x]


def people(reviews, login):
    return [r for r in reviews if r.get('submittedAt') and r.get('author')
            and r['author']['__typename'] == 'User' and r['author']['login'] != login]


def development(ctx):
    start, end = period(ctx)
    def inside(value):
        return bool(value) and start <= instant(value) < end

    projects = defaultdict(set)
    private = set()
    hours = [0] * 24
    def record(repo, stamp):
        dt = instant(stamp).astimezone(ctx.tz)
        name = repo['nameWithOwner']
        day = dt.date().isoformat()
        projects[name].add(day)
        hours[dt.hour] += 1
        if repo['visibility'] != 'PUBLIC':
            private.add(name)

    stars = {}
    for edge in pages('viewer','starredRepositories',', orderBy:{field:STARRED_AT,direction:DESC}',
                      'starredAt node{id}', key='edges'):
        if instant(edge['starredAt']) < start:
            break
        if edge.get('node') and inside(edge['starredAt']):
            stars[edge['node']['id']] = instant(edge['starredAt'])

    metrics = dict(openNow=0, opened=0, merged=0, discarded=0,
                   selfMerged=0, solo=0, firstApproved=0, decisions=0, night=0,
                   friday=0, weekend=0, ai=0, comments=0, longestThread=0)
    durations, waits, star_pr = [], [], []
    incoming = Counter()
    months = [0] * 12
    review_fields = 'author{__typename login} submittedAt state'
    fields = ('id createdAt updatedAt closedAt mergedAt mergedBy{login} body ' +
              REPO + ' reviews(first:20){pageInfo{hasNextPage} nodes{' + review_fields + '}}' +
              ' reviewThreads(first:20){pageInfo{hasNextPage} nodes{comments{totalCount}}}' +
              ' commits(first:15){pageInfo{hasNextPage} nodes{commit{message}}}')
    seen = set()
    for pr in pages('viewer', 'pullRequests', ORDER, fields):
        if instant(pr['updatedAt']) < start:
            break
        if pr['id'] in seen:
            continue
        seen.add(pr['id'])
        repo = pr['repository']
        created = instant(pr['createdAt']).astimezone(ctx.tz)
        if inside(pr['createdAt']):
            record(repo, pr['createdAt'])
            metrics['opened'] += 1
            metrics['openNow'] += not pr['closedAt']
            metrics['night'] += created.hour < 6
            metrics['friday'] += created.weekday() == 4 and created.hour >= 18
            if repo['visibility'] == 'PUBLIC' and repo['id'] in stars and created > stars[repo['id']]:
                star_pr.append((created - stars[repo['id']]).days)
        if not pr['mergedAt'] and inside(pr['closedAt']):
            metrics['discarded'] += 1
        reviews = people(rows(pr, 'reviews', review_fields), ctx.login)
        incoming.update({r['author']['login'] for r in reviews if inside(r['submittedAt'])})
        if not inside(pr['mergedAt']):
            continue
        merged = instant(pr['mergedAt']).astimezone(ctx.tz)
        months[merged.month - 1] += 1
        metrics['merged'] += 1
        metrics['weekend'] += merged.weekday() >= 5
        durations.append((merged.timestamp() - created.timestamp(), created.date().isoformat(), merged.date().isoformat()))
        before = sorted((r for r in reviews if instant(r['submittedAt']) <= merged), key=lambda r:r['submittedAt'])
        if before:
            waits.append(instant(before[0]['submittedAt']).timestamp() - created.timestamp())
        if (pr['mergedBy'] or {}).get('login') == ctx.login:
            record(repo, pr['mergedAt'])
            metrics['selfMerged'] += 1
            metrics['solo'] += bool(pr['reviews']) and not before
        decision = next((r['state'] for r in before if r['state'] in ('APPROVED','CHANGES_REQUESTED')), None)
        if decision:
            metrics['decisions'] += 1
            metrics['firstApproved'] += decision == 'APPROVED'
        for thread in rows(pr, 'reviewThreads', 'comments{totalCount}'):
            size = thread['comments']['totalCount']
            metrics['comments'] += size
            metrics['longestThread'] = max(metrics['longestThread'], size)
        marked = MARKER.search(pr['body'] or '') or any(
            MARKER.search(item['commit']['message']) for item in rows(pr,'commits','commit{message}'))
        metrics['ai'] += bool(marked)
    if durations:
        longest = max(durations)
        metrics.update(fast=min(durations)[0], slow=longest[0], span=longest[1:],
                       median=median(item[0] for item in durations),
                       aiShare=round(100*metrics['ai']/metrics['merged']))
    if waits:
        metrics['firstReview'] = median(waits)

    outgoing = Counter()
    approvals = review_count = 0
    cursor = None
    reviewed = set()
    while True:
        query = """query($start:DateTime!, $end:DateTime!, $cursor:String){
          viewer{contributionsCollection(from:$start,to:$end){
            pullRequestReviewContributions(first:50,after:$cursor){
              pageInfo{hasNextPage endCursor}
              nodes{pullRequest{id author{login} repository{id nameWithOwner visibility}
                reviews(first:20,author:LOGIN){pageInfo{hasNextPage} nodes{submittedAt state}}}}
            }
          }}
        }""".replace('LOGIN', json.dumps(ctx.login))
        result = api(query,start=start.isoformat(),end=(end-timedelta(seconds=1)).isoformat(),cursor=cursor)
        batch = result['viewer']['contributionsCollection']['pullRequestReviewContributions']
        for node in batch['nodes']:
            pr = node.get('pullRequest')
            if not pr or pr['id'] in reviewed or not pr['author'] or pr['author']['login'] == ctx.login:
                continue
            if not pr.get('reviews'):
                continue
            reviews = pr['reviews']['nodes']
            if pr['reviews']['pageInfo']['hasNextPage']:
                reviews = pages('PullRequest','reviews',', author:'+json.dumps(ctx.login),'submittedAt state',id=pr['id'])
            for review in reviews:
                if inside(review['submittedAt']):
                    record(pr['repository'], review['submittedAt'])
                    if pr['id'] not in reviewed:
                        outgoing[pr['author']['login']] += 1
                        reviewed.add(pr['id'])
                    review_count += 1
                    approvals += review['state'] == 'APPROVED'
        if not batch['pageInfo']['hasNextPage']:
            break
        cursor = batch['pageInfo']['endCursor']

    issues = closed = linked = 0
    fields = 'id createdAt updatedAt closedAt ' + REPO + ' timelineItems(last:1,itemTypes:[CLOSED_EVENT]){nodes{... on ClosedEvent{actor{login} closer{... on PullRequest{author{login}}}}}}'
    for issue in pages('viewer','issues',ORDER,fields):
        if instant(issue['updatedAt']) < start:
            break
        if inside(issue['createdAt']):
            record(issue['repository'], issue['createdAt'])
            issues += 1
        if inside(issue['closedAt']):
            for event in issue['timelineItems']['nodes']:
                closed += (event.get('actor') or {}).get('login') == ctx.login
                linked += ((event.get('closer') or {}).get('author') or {}).get('login') == ctx.login

    mutual = incoming & outgoing
    return dict(metrics, projectDays=[[name,sorted(days),name in private] for name,days in projects.items()], hours=hours, months=months, stars=len(stars), starDays=min(star_pr, default=None),
                issues=issues, closed=closed, linked=linked, reviews=review_count, reviewed=len(reviewed),
                approvals=approvals, incoming=incoming.most_common(3), outgoing=outgoing.most_common(3),
                mutual=[[name,incoming[name],outgoing[name]] for name,_ in mutual.most_common(3)])


def received(ctx):
    start, end = period(ctx)
    count = 0
    for repo in pages('viewer','repositories',', ownerAffiliations:[OWNER]', 'id isFork stargazerCount'):
        if repo['isFork'] or not repo['stargazerCount']:
            continue
        for star in pages('Repository','stargazers',', orderBy:{field:STARRED_AT,direction:DESC}',
                          'starredAt',key='edges',id=repo['id']):
            stamp = instant(star['starredAt'])
            if stamp < start:
                break
            count += stamp < end
    return {'received':count}
