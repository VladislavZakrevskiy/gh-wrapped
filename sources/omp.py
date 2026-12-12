"""OMP session journals and file-change hunks."""
import json
from datetime import datetime

from config import cwd_allowed
from .common import add_model, add_tokens, new_agent, norm_tool, note_prompt, extra_tool, parse_iso, project_of


def records(path, agent):
    bad = 0
    with path.open('rb') as stream:
        for line in stream:
            try:
                event = json.loads(line)
            except (ValueError, UnicodeError):
                bad += 1
                continue
            if isinstance(event, dict):
                yield event
            else:
                bad += 1
    if bad:
        agent['notes'].append(f'{path.name}: skipped {bad} invalid records')


def activity(agent, dt, *, session=0, turn=0, tool=0, tokens=0):
    date = dt.date().isoformat()
    day = agent['days'].setdefault(date, dict(sessions=0, turns=0, tools=0, tokens=0))
    month = agent['months'].setdefault(date[:7], dict(sessions=0, turns=0, tokens=0))
    for slot in (day, month):
        slot['sessions'] += session
        slot['turns'] += turn
        slot['tokens'] += tokens
    day['tools'] += tool
    agent['hours'][dt.hour] += turn + tool
    if not agent['first'] or date < agent['first']:
        agent['first'] = date
    if not agent['last'] or date > agent['last']:
        agent['last'] = date


def _allowed(path, ctx):
    try:
        with path.open('rb') as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                except Exception:
                    continue
                if event.get('type') == 'session' and event.get('cwd'):
                    return cwd_allowed(ctx, event['cwd'])
                if event.get('type') == 'message':
                    return True
    except OSError:
        return False
    return True


def scan(ctx, progress=None) -> dict:
    root = ctx.source_path('omp') / 'sessions'
    agent = new_agent()
    files = set()
    for path in root.rglob('*.jsonl'):
        if path.name == 'changes.jsonl':
            for e in records(path, agent):
                if e.get('type') != 'change' or not isinstance(e.get('at'), (float, int)):
                    continue
                dt = datetime.fromtimestamp(e['at'] / 1000, ctx.tz)
                if dt.year != ctx.year:
                    continue
                agent['present'] = True
                activity(agent, dt)
                changes = agent['changes']
                changes['edits'] += 1
                if e.get('path'):
                    files.add(e['path'])
                hunks = e.get('edit')
                if not isinstance(hunks, list):
                    continue
                for _, removed, added in hunks:
                    changes['added'] += len(added)
                    changes['deleted'] += removed
            continue
        if not _allowed(path, ctx):
            agent['notes'].append(f'skip external cwd: {path.name}')
            continue
        parts = path.relative_to(root).parts
        sub = len(parts) > 2
        slug = parts[0].casefold() if len(parts) > 1 else ""
        automated = "-wt-" in slug or "factory" in slug
        seen = set()
        called = set()
        results = {}
        previous_prompt = None
        first = None
        has_user_prompt = False
        project = 'other'
        for e in records(path, agent):
            kind = e.get('type')
            if kind == 'session':
                sub |= bool(e.get('parentSession'))
                project = project_of(e.get('cwd'))
            dt = parse_iso(e.get('timestamp'))
            if not dt:
                continue
            dt = dt.astimezone(ctx.tz)
            msg = e.get('message') or {}
            role = msg.get('role')
            human_turn = kind == 'message' and role == 'user' and msg.get('attribution') == 'user'
            if human_turn and not has_user_prompt:
                has_user_prompt = True
                content = msg.get('content', '')
                if isinstance(content, list):
                    content = '\n'.join(b['text'] for b in content if isinstance(b, dict)
                                        and b.get('type') == 'text' and isinstance(b.get('text'), str))
                if isinstance(content, str):
                    prompt = content.casefold()
                    automated |= 'используй скилл' in prompt or 'task.md' in prompt
            if dt.year != ctx.year:
                continue
            if first is None:
                first = dt
            if e.get('id'):
                if e['id'] in seen:
                    continue
                seen.add(e['id'])
            if human_turn and not automated and not sub:
                previous_prompt = note_prompt(agent,msg.get('content'),dt.date(),previous_prompt)
                agent['turns'] += 1
                activity(agent, dt, turn=1)
            if kind == 'message' and role == 'toolResult':
                agent['tool_errors'] += bool(msg.get('isError'))
                results[msg.get('toolCallId') or e.get('id') or len(results)] = (msg.get('toolName'), dt)
            if kind == 'message' and role == 'assistant':
                for block in msg.get('content', []):
                    if isinstance(block, dict) and block.get('type') == 'toolCall':
                        called.add(block.get('id'))
                        extra_tool(agent, block)
                        key = norm_tool(block.get('name'))
                        agent['tools'][key] = agent['tools'].get(key, 0) + 1
                        activity(agent, dt, tool=1)
                source = msg
            elif kind == 'model_usage':
                source = e
            else:
                continue
            usage = source.get('usage')
            if not isinstance(usage, dict):
                continue
            agent['service_calls' if kind == 'model_usage' else 'calls'] += 1
            counts = [usage.get(k, 0) for k in ('input', 'output', 'cacheRead', 'cacheWrite')]
            cost = usage.get('cost')
            if isinstance(cost, dict):
                cost = cost.get('total')
            if cost is not None:
                agent['cost'] = (agent['cost'] or 0) + cost
                agent['cost_source'] = 'omp'
            model = (source.get('model') or 'unknown').split('/')[-1]
            add_model(agent, model, inp=counts[0], out=counts[1], cache_read=counts[2], cache_write=counts[3], cost=cost)
            add_tokens(agent, *counts)
            activity(agent, dt, tokens=sum(counts))
        for tool_id in results.keys() - called:
            name, dt = results[tool_id]
            key = norm_tool(name)
            agent['tools'][key] = agent['tools'].get(key, 0) + 1
            activity(agent, dt, tool=1)
        if first:
            agent['present'] = True
            agent['subagents' if sub else 'sessions'] += 1
            if not sub:
                agent['auto_sessions'] += automated or not has_user_prompt
                agent['projects'][project] = agent['projects'].get(project, 0) + 1
            activity(agent, first, session=int(not sub))
    agent['changes']['files'] = len(files)
    return agent
