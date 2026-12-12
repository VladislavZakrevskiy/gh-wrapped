"""Claude Code project transcripts."""
import json
from uuid import UUID

from .common import add_model, add_tokens, new_agent, norm_tool, note_prompt, extra_tool, parse_iso, project_of
from config import cwd_allowed
from .omp import activity, records


def scan(ctx, progress=None) -> dict:
    agent = new_agent()
    root = ctx.source_path('claude')
    responses, prompts, tools = set(), set(), set()
    for path in root.rglob('*.jsonl'):
        try:
            with path.open('rb') as probe:
                first = json.loads(next(probe, b'{}'))
            if not cwd_allowed(ctx, first.get('cwd')):
                agent['notes'].append(f'skip external cwd: {path.name}')
                continue
        except (OSError, ValueError):
            pass
        nested = 'subagents' in path.relative_to(root).parts[:-1]
        if not nested:
            try:
                UUID(path.stem)
            except ValueError:
                continue
        previous_prompt = None
        first = None
        has_main_messages = False
        has_side_messages = False
        project = 'other'
        cost = None
        last_dt = None
        for e in records(path, agent):
            kind = e.get('type')
            dt = parse_iso(e.get('timestamp'))
            if dt:
                last_dt = dt.astimezone(ctx.tz)
            if kind == 'cost-state':
                if last_dt and last_dt.year == ctx.year and e.get('totalCostUSD') is not None:
                    cost = e['totalCostUSD']
                continue
            if not dt or last_dt.year != ctx.year:
                continue
            dt = last_dt
            first = min(first, dt) if first else dt
            if e.get('cwd'):
                project = project_of(e['cwd'])
            if kind not in ('assistant', 'user'):
                continue
            if e.get('isSidechain'):
                has_side_messages = True
            else:
                has_main_messages = True
            msg = e.get('message') or {}
            content = msg.get('content', [])
            blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
            if kind == 'user':
                prompt = (path.stem, e.get('promptId'))
                if (prompt[1] and not nested and not e.get('isSidechain') and not e.get('isMeta')
                        and not any(b.get('type') == 'tool_result' for b in blocks) and prompt not in prompts):
                    prompts.add(prompt)
                    previous_prompt = note_prompt(agent,content,dt.date(),previous_prompt)
                    agent['turns'] += 1
                    activity(agent, dt, turn=1)
                continue
            response = (msg.get('id') or e.get('uuid'), e.get('requestId'))
            for i, block in enumerate(blocks):
                key = block.get('id') or (response, i)
                if block.get('type') == 'tool_use' and key not in tools:
                    tools.add(key)
                    extra_tool(agent, block)
                    name = norm_tool(block.get('name'))
                    agent['tools'][name] = agent['tools'].get(name, 0) + 1
                    activity(agent, dt, tool=1)
            usage = msg.get('usage')
            if not usage or response in responses or msg.get('model') == '<synthetic>':
                continue
            responses.add(response)
            counts = [usage.get(k, 0) for k in ('input_tokens', 'output_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens')]
            agent['calls'] += 1
            add_tokens(agent, *counts)
            add_model(agent, (msg.get('model') or 'unknown').split('/')[-1], inp=counts[0], out=counts[1], cache_read=counts[2], cache_write=counts[3])
            activity(agent, dt, tokens=sum(counts))
        if first:
            side = nested or (has_side_messages and not has_main_messages)
            agent['present'] = True
            agent['subagents' if side else 'sessions'] += 1
            activity(agent, first, session=int(not side))
            if not side:
                agent['projects'][project] = agent['projects'].get(project, 0) + 1
            if cost is not None and not side:
                agent['cost'] = (agent['cost'] or 0) + cost
                agent['cost_source'] = 'claude'
    return agent
