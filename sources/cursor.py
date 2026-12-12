"""Cursor's local commit-scoring database."""
import sqlite3
from contextlib import closing
from datetime import datetime

from .common import new_agent
from .omp import activity


def scan(ctx, progress=None) -> dict:
    agent = new_agent()
    path = ctx.source_path('cursor')
    if not path.is_file():
        return agent
    scores = []
    seen = set()
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            rows = db.execute('SELECT commitHash, scoredAt, v2AiPercentage, linesAdded, linesDeleted FROM scored_commits ORDER BY scoredAt DESC')
            for commit, stamp, score, added, deleted in rows:
                try:
                    dt = datetime.fromtimestamp(stamp / 1000, ctx.tz)
                except (TypeError, ValueError, OverflowError, OSError):
                    agent['notes'].append('Invalid scoredAt')
                    continue
                if dt.year != ctx.year or commit in seen:
                    continue
                seen.add(commit)
                agent["changes"]["added"] += added or 0
                agent["changes"]["deleted"] += deleted or 0
                activity(agent, dt)
                if score is not None:
                    try:
                        scores.append(float(score))
                    except ValueError:
                        agent['notes'].append('Invalid v2AiPercentage')
    except sqlite3.Error as exc:
        agent['notes'].append(str(exc))
    if seen:
        agent['present'] = True
        agent['notes'].append(f'Commits: {len(seen)}')
    if scores:
        agent['notes'].append(f'Mean v2AiPercentage: {sum(scores) / len(scores):.2f}%')
    return agent
