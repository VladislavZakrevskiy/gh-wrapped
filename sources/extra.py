"""Clients that expose dated user messages."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime

from sources.common import add_day, add_month, new_agent, parse_iso


def messages(root, client, ctx):
    if client == 'opencode':
        if root.is_file():
            with closing(sqlite3.connect(root.as_uri()+'?mode=ro', uri=True)) as db:
                query = """SELECT m.session_id, m.time_created FROM message m
                           JOIN session s ON s.id=m.session_id
                           WHERE s.parent_id IS NULL AND CASE WHEN json_valid(m.data)
                           THEN json_extract(m.data,'$.role')='user' END"""
                for session, stamp in db.execute(query):
                    if isinstance(stamp, (float, int)):
                        yield session, datetime.fromtimestamp(stamp/1000,ctx.tz)
        return
    if client == 'pi':
        for path in root.rglob('*.jsonl'):
            session = path.stem
            with path.open(errors='replace') as stream:
                for line in stream:
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(item,dict):
                        continue
                    if item.get('type') == 'session':
                        session = item.get('id') or session
                    msg = item.get('message')
                    if isinstance(msg,dict) and msg.get('role') == 'user':
                        yield session, parse_iso(item.get('timestamp'))
        return
    for path in root.glob('*/chats/session-*.json'):
        try:
            data = json.loads(path.read_text())
        except (ValueError,OSError):
            continue
        if not isinstance(data,dict) or not isinstance(data.get('messages'),list):
            continue
        for row in data['messages']:
            if isinstance(row,dict) and row.get('type') == 'user':
                yield data.get('sessionId') or path.stem, parse_iso(row.get('timestamp'))


def scan(ctx, client):
    agent = new_agent()
    sessions = {}
    seen = set()
    for sid, stamp in messages(ctx.source_path(client), client, ctx):
        if not stamp or (sid,stamp) in seen:
            continue
        dt = stamp.astimezone(ctx.tz)
        if dt.year != ctx.year:
            continue
        seen.add((sid,stamp))
        sessions[sid] = min(dt,sessions.get(sid,dt))
        add_day(agent, dt, turn=1)
        add_month(agent, dt, turn=1)
    for dt in sessions.values():
        add_day(agent, dt, session=1)
        add_month(agent, dt, session=1)
    agent.update(present=bool(sessions), sessions=len(sessions), turns=len(seen))
    return agent
