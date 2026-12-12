"""Aggregate local Codex CLI rollouts without retaining prompts or tool arguments."""
from contextlib import closing
import codecs
import hashlib
import json
import re
import sqlite3
import struct
from collections import defaultdict

from sources.common import add_model, add_tokens, new_agent, norm_tool, note_prompt, extra_tool, parse_iso, project_of
from config import cwd_allowed


# Standard envelopes put both discriminators before any large content or arguments.
_HEADER = re.compile(rb'^\{"timestamp":"[^"]+"(?:,"ordinal":\d+)?,"type":"([^"]+)","payload":\{(?:"type":"([^"]+)")?')
_DATA_URL = re.compile(rb'base64,[A-Za-z0-9+/=]{4096,}')
_TYPES = {b'session_meta', b'turn_context'}
_EVENTS = {b'token_count', b'user_message', b'task_started', b'task_complete', b'turn_aborted', b'function_call',
           b'custom_tool_call', b'exec_command', b'apply_patch'}
_FIELDS = ('input_tokens', 'cached_input_tokens', 'output_tokens', 'total_tokens')


def _vector(usage):
    values = tuple(usage.get(key, 0) for key in _FIELDS)
    if any(type(n) is not int or n < 0 for n in values):
        raise ValueError('invalid token count')
    return values


def _record(agent, dt, *, session=0, turn=0, tool=0, tokens=0):
    day = dt.date().isoformat()
    month = agent['months'].setdefault(day[:7], dict(sessions=0, turns=0, tokens=0))
    daily = agent['days'].setdefault(day, dict(sessions=0, turns=0, tools=0, tokens=0))
    for slot in (month, daily):
        slot['sessions'] += session
        slot['turns'] += turn
        slot['tokens'] += tokens
    daily['tools'] += tool
    agent['hours'][dt.hour] += turn + tool


def _event_key(*parts):
    return hashlib.blake2b(repr(parts).encode(), digest_size=16).digest()


def _valid_unused(raw, validator):
    # Validate discarded payloads without constructing large Python object graphs.
    if len(raw) >= 1024 * 1024:
        # Image bytes inside data URLs cannot contain JSON delimiters or escapes.
        raw = _DATA_URL.sub(b'base64,', raw)
    if not raw.isascii():
        if len(raw) < 1024 * 1024:
            raw.decode('utf-8')
        else:
            decoder = codecs.getincrementaldecoder('utf-8')()
            view = memoryview(raw)
            for i in range(0, len(raw), 1024 * 1024):
                decoder.decode(view[i:i + 1024 * 1024])
            decoder.decode(b'', final=True)
    if validator is None:
        json.loads(raw)
        return True
    return validator.execute("SELECT json_valid(CAST(? AS TEXT))", (raw,)).fetchone()[0]


def _thread(ctx, agent, paths, seen, local, validator):
    previous = (0, 0, 0, 0)
    final = 0
    updates = []
    models = {}
    human = set()
    previous_prompt = None
    starts = {}
    intervals = {}
    bad = 0
    registered = False
    last_minute = None
    for path in paths:
        sid = turn = None
        cutoff = -1
        with path.open('rb', buffering=1024 * 1024) as stream:
            for index, raw in enumerate(stream):
                header = _HEADER.match(raw)
                try:
                    if header and header[1] not in _TYPES and header[2] not in _EVENTS and (
                        header[2] or header[1] not in (b'event_msg', b'response_item')
                    ):
                        if not _valid_unused(raw, validator):
                            raise ValueError('invalid JSON')
                        row = None
                        stamp = raw[14:raw.index(b'"', 14)]
                        ordinal = index
                    else:
                        row = json.loads(raw)
                        stamp = row.get('timestamp')
                        ordinal = row.get('ordinal', index)
                    if sid and ordinal > cutoff and stamp:
                        minute = stamp[:16]
                        if minute != last_minute:
                            dt = parse_iso(stamp.decode() if isinstance(stamp, bytes) else stamp)
                            if dt and dt.astimezone(ctx.tz).year == ctx.year:
                                _record(agent, dt.astimezone(ctx.tz))
                            last_minute = minute
                    if row is None:
                        continue
                    kind = row['type']
                    p = row['payload']
                    event = p.get('type') if isinstance(p, dict) else None
                    if kind == 'session_meta' and sid is None:
                        sid = p['id']
                        start = parse_iso(p.get('timestamp') or row.get('timestamp'))
                        if not cwd_allowed(ctx, p.get('cwd')):
                            return bad
                        source = p.get('source')
                        sub = (isinstance(source, dict) and 'subagent' in source or
                               p.get('thread_source') == 'guardian_review' or source == 'guardian_review')
                        cutoff = p.get('subagent_history_start_ordinal')
                        cutoff = -1 if cutoff is None else cutoff
                        project = project_of(p.get('cwd'))
                        continue
                    if sid is None:
                        continue
                    if not registered and row.get('ordinal', index) > cutoff:
                        event_time = parse_iso(row.get('timestamp'))
                        if event_time and event_time.astimezone(ctx.tz).year == ctx.year:
                            registered = True
                            agent['subagents' if sub else 'sessions'] += 1
                            agent['auto_sessions'] += int(sub)
                            agent['projects'][project] = 1
                            local_start = start.astimezone(ctx.tz) if start else None
                            first = local_start if local_start and local_start.year == ctx.year else event_time.astimezone(ctx.tz)
                            _record(agent, first, session=int(not sub))
                    prefix = row.get('ordinal', index) <= cutoff
                    if kind == 'event_msg' and event == 'token_count' and p.get('info'):
                        info = p['info']
                        vector = _vector(info['total_token_usage'])
                        last = _vector(info.get('last_token_usage') or {})
                        final = vector[3]
                        usage_turn = p.get('turn_id') or turn or sid
                        key = _event_key(usage_turn, final, last[3])
                        if prefix:
                            previous = vector
                            continue
                        duplicate = key in seen or key in local
                        local.add(key)
                        if final <= previous[3]:
                            continue
                        delta = tuple(a - b for a, b in zip(vector, previous))
                        first_child_reading = sub and previous[3] == 0
                        previous = vector
                        if duplicate:
                            continue
                        if first_child_reading and info.get('last_token_usage') and last[3] < delta[3]:
                            delta = last
                        dt = parse_iso(row.get('timestamp'))
                        if dt and dt.astimezone(ctx.tz).year == ctx.year:
                            updates.append((dt.astimezone(ctx.tz), usage_turn, models.get(usage_turn), delta))
                        continue
                    if prefix:
                        continue
                    if not sub and kind == 'event_msg' and p.get('turn_id'):
                        tid = p['turn_id']
                        if event == 'task_started':
                            starts[tid] = parse_iso(row['timestamp']).timestamp()
                        elif event in ('task_complete', 'turn_aborted') and tid in starts:
                            intervals[tid] = [starts[tid], parse_iso(row['timestamp']).timestamp()]
                    if kind == 'turn_context' or (kind == 'event_msg' and event == 'task_started'):
                        turn = p.get('turn_id', turn)
                        if kind == 'turn_context' and p.get('model'):
                            models[turn or sid] = p['model'].split('/')[-1].lower()
                        continue
                    dt = parse_iso(row.get('timestamp'))
                    if not dt or dt.astimezone(ctx.tz).year != ctx.year:
                        continue
                    dt = dt.astimezone(ctx.tz)
                    if kind == 'event_msg' and event == 'user_message' and not sub:
                        identity = p.get('turn_id') or turn or row['timestamp']
                        if identity not in human:
                            human.add(identity)
                            previous_prompt = note_prompt(agent,p.get('message'),dt.date(),previous_prompt)
                            agent['turns'] += 1
                            _record(agent, dt, turn=1)
                    if kind == 'response_item' and event in ('function_call', 'custom_tool_call',
                                                              'exec_command', 'apply_patch'):
                        call = p.get('call_id')
                        if call:
                            key = _event_key(call)
                            duplicate = key in seen or key in local
                            local.add(key)
                            if duplicate:
                                continue
                        extra_tool(agent, p)
                        name = p.get('name', event).split('.')[-1]
                        tool = norm_tool({'apply_patch': 'edit', 'spawn_agent': 'task'}.get(name, name))
                        agent['tools'][tool] = agent['tools'].get(tool, 0) + 1
                        _record(agent, dt, tool=1)
                except (ValueError, KeyError, TypeError, AttributeError):
                    bad += 1
    # A resumed log can end below its earlier high-water mark.
    missing = 0
    for dt, turn, model, (inp, cached, out, change) in updates:
        budget = min(final, change)
        out = min(max(out, 0), budget)
        inp = min(max(inp, 0), budget - out)
        cached = min(max(cached, 0), inp)
        final -= budget
        missing += budget - inp - out
        agent['calls'] += 1
        add_tokens(agent, inp - cached, out, cached)
        add_model(agent, model or models.get(turn), inp=inp - cached, out=out, cache_read=cached)
        _record(agent, dt, tokens=inp + out)
    agent["intervals"] = list(intervals.values())
    return bad, missing


def scan(ctx, progress=None) -> dict:
    root = ctx.source_path('codex')
    agent = new_agent(False)
    files = sorted(root.rglob('rollout-*.jsonl'))
    files += sorted((root.parent / 'archived_sessions').rglob('*.jsonl'))
    if not files:
        return agent
    cache = ctx.cache_dir / 'codex' / 'threads.sqlite3'
    with closing(sqlite3.connect(':memory:')) as validator:
        try:
            validator.execute("SELECT json_valid('{}')")
        except sqlite3.OperationalError:
            validator = None
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(cache)) as db, db:
                return _scan(ctx, files, db, validator)
        except (sqlite3.Error, PermissionError):
            return _scan(ctx, files, None, validator)


def _scan(ctx, files, db, validator):
    agent = new_agent(True)
    # Persist one aggregate per logical thread. Reuse it only when the same
    # observation IDs were already claimed by earlier threads in this scan.
    if db:
        db.execute('CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, stamp TEXT, sid TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS threads (sid TEXT PRIMARY KEY, stamp TEXT, '
                   'result TEXT, keys BLOB, overlap BLOB)')
    groups = defaultdict(list)
    stamps = {}
    known = dict((p, (stamp, sid)) for p, stamp, sid in db.execute('SELECT * FROM files')) if db else {}
    for path in files:
        stat = path.stat()
        stamp = str((stat.st_size, stat.st_mtime_ns))
        stamps[path] = stamp
        saved = known.get(str(path))
        if saved and saved[0] == stamp and not ctx.refresh:
            groups[saved[1]].append(path)
            continue
        with path.open('rb') as stream:
            for raw in stream:
                try:
                    row = json.loads(raw)
                    if row['type'] == 'session_meta':
                        sid = row['payload']['id']
                        groups[sid].append(path)
                        if db:
                            db.execute('INSERT OR REPLACE INTO files VALUES (?,?,?)',
                                       (str(path), stamp, sid))
                        break
                except (ValueError, TypeError, KeyError):
                    continue
            else:
                agent['notes'].append(f'Missing session_meta: {path.name}')
    seen = set()
    bad = missing = 0
    for sid, paths in groups.items():
        stamp = str((6, ctx.include_external, ctx.tz_name, [(str(p), stamps[p]) for p in paths]))
        cached = db.execute('SELECT result, keys, overlap FROM threads WHERE sid=? AND stamp=?',
                            (sid, stamp)).fetchone() if db and not ctx.refresh else None
        if cached:
            local = {item for item, in struct.iter_unpack('16s', cached[1])}
            if b''.join(sorted(local & seen)) != cached[2]:
                cached = None
        if cached:
            part, (errors, gap) = json.loads(cached[0])
        else:
            local = set()
            part = new_agent(True)
            errors, gap = _thread(ctx, part, paths, seen, local, validator)
            if db:
                db.execute('INSERT OR REPLACE INTO threads VALUES (?,?,?,?,?)',
                           (sid, stamp, json.dumps([part, (errors, gap)]), b''.join(local),
                            b''.join(sorted(local & seen))))
        seen.update(local)
        bad += errors
        missing += gap
        for field in ('sessions', 'subagents', 'auto_sessions', 'calls', 'turns'):
            agent[field] += part[field]
        agent['returns'] = max(agent['returns'],part['returns'])
        agent['intervals'].extend(part['intervals'])
        for field in ('tokens', 'tools', 'projects', 'extras', 'phrases'):
            for name, count in part[field].items():
                agent[field][name] = agent[field].get(name, 0) + count
        for field in ('models', 'days', 'months'):
            for name, values in part[field].items():
                slot = agent[field].setdefault(name, {})
                for k, v in values.items():
                    slot[k] = slot.get(k, 0) + v if v is not None else None
        for hour, count in enumerate(part['hours']):
            agent['hours'][hour] += count
    if agent['days']:
        agent['first'], agent['last'] = min(agent['days']), max(agent['days'])
    if missing:
        agent['notes'].append(f'Codex tokens without an input/output breakdown: {missing}')
    if bad:
        agent['notes'].append(f'Skipped malformed Codex records: {bad}')
    return agent
