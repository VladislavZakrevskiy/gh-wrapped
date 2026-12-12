"""Общие структуры и хелперы парсеров."""
from __future__ import annotations

import json
from functools import lru_cache
import subprocess
from pathlib import Path
import re
from datetime import datetime, timezone

TOOL_ALIASES = {
    "read": "read", "read_file": "read", "view": "read", "open": "read",
    "edit": "edit", "edit_file": "edit", "str_replace": "edit", "write": "write",
    "write_file": "write", "create": "write",
    "bash": "bash", "shell": "bash", "exec": "bash", "exec_command": "bash",
    "command": "bash", "terminal": "bash",
    "grep": "grep", "rg": "grep", "search": "grep", "glob": "grep", "find": "grep",
    "task": "task", "agent": "task", "subagent": "task", "spawn": "task",
    "web_search": "web", "web": "web", "fetch": "web", "webfetch": "web",
    "todowrite": "other", "todo": "other", "update_plan": "other",
}


def norm_tool(name):
    key = re.sub(r"[^a-z0-9_]+", "_", str(name or "").lower()).strip("_")
    return TOOL_ALIASES.get(key, "mcp" if key.startswith("mcp") else "other")


def new_agent(present=False):
    return {
        "present": bool(present),
        "sessions": 0, "subagents": 0, "auto_sessions": 0,
        "turns": 0, "calls": 0, "service_calls": 0,
        "tokens": {"input": 0, "output": 0, "cache_read": 0,
                   "cache_write": 0, "total": 0},
        "cost": None, "cost_source": None,
        "models": {}, "tools": {}, "tool_errors": 0,
        "changes": {"files": 0, "added": 0, "deleted": 0, "edits": 0},
        "months": {}, "days": {}, "hours": [0] * 24,
        "phrases": {}, "returns": 0, "intervals": [], "extras": {}, "projects": {}, "first": None, "last": None, "notes": [],
    }


def add_tokens(agent, inp=0, out=0, cache_read=0, cache_write=0):
    t = agent["tokens"]
    t["input"] += max(0, int(inp or 0))
    t["output"] += max(0, int(out or 0))
    t["cache_read"] += max(0, int(cache_read or 0))
    t["cache_write"] += max(0, int(cache_write or 0))
    t["total"] = t["input"] + t["output"] + t["cache_read"] + t["cache_write"]


def add_model(agent, model, *, calls=1, inp=0, out=0, cache_read=0,
              cache_write=0, cost=None):
    key = str(model or "unknown").strip().lower()
    slot = agent["models"].setdefault(key, {
        "calls": 0, "input": 0, "output": 0,
        "cache_read": 0, "cache_write": 0, "cost": None,
    })
    slot["calls"] += int(calls or 0)
    slot["input"] += int(inp or 0)
    slot["output"] += int(out or 0)
    slot["cache_read"] += int(cache_read or 0)
    slot["cache_write"] += int(cache_write or 0)
    if cost is not None:
        slot["cost"] = (slot["cost"] or 0.0) + float(cost)


def add_day(agent, dt, *, session=0, turn=0, tool=0, tokens=0):
    if dt is None:
        return
    day = dt.strftime("%Y-%m-%d") if hasattr(dt, "strftime") else str(dt)[:10]
    slot = agent["days"].setdefault(day, {"sessions": 0, "turns": 0, "tools": 0, "tokens": 0})
    slot["sessions"] += session
    slot["turns"] += turn
    slot["tools"] += tool
    slot["tokens"] += tokens
    if hasattr(dt, "hour") and (turn or tool or tokens):
        agent["hours"][dt.hour] += 1
    if not agent["first"] or day < agent["first"]:
        agent["first"] = day
    if not agent["last"] or day > agent["last"]:
        agent["last"] = day


def add_month(agent, dt, *, session=0, turn=0, tokens=0):
    if dt is None:
        return
    key = dt.strftime("%Y-%m")
    slot = agent["months"].setdefault(key, {"sessions": 0, "turns": 0, "tokens": 0})
    slot["sessions"] += session
    slot["turns"] += turn
    slot["tokens"] += tokens


def parse_iso(value):
    if not value:
        return None
    try:
        text = str(value).replace("Z", "+00:00")
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def iter_jsonl(path, limit=None):
    """Терпимый к битым строкам построчный JSONL."""
    with open(path, "rb") as fh:
        for i, raw in enumerate(fh):
            if limit is not None and i >= limit:
                break
            if not raw.strip():
                continue
            try:
                yield json.loads(raw)
            except Exception:
                continue


@lru_cache(maxsize=2048)
def project_of(cwd):
    if not cwd:
        return "other"
    path = Path(cwd)
    for directory in (path, *path.parents):
        if (directory / ".git").exists():
            try:
                remote = subprocess.run(["git","-C",str(directory),"config","--get","remote.origin.url"],
                                        capture_output=True,text=True,timeout=3).stdout.strip()
                match = re.fullmatch(r"(?:https://github.com/|git@github.com:|ssh://git@github.com/)([\w.-]+/[\w.-]+?)(?:\.git)?", remote)
                if match:
                    return "github:" + match[1].lower()
            except (OSError,subprocess.TimeoutExpired):
                pass
            return str(directory)
    return str(path)


def extra_tool(agent, call):
    name = call.get("name") or ""
    qualified = name if name.startswith("mcp__") else call.get("namespace") or ""
    key = None
    if qualified.startswith("mcp__"):
        key = "MCP · " + qualified.split("__")[1]
    elif name.lower() == "skill":
        skill = (call.get("input") or {}).get("skill")
        if isinstance(skill, str):
            key = "Skill · " + skill
    elif name.lower() in ("read", "read_file"):
        args = call.get("arguments") or call.get("input") or {}
        if isinstance(args,str):
            try:
                args = json.loads(args)
            except ValueError:
                return
        if isinstance(args,dict):
            path = Path(str(args.get("path") or args.get("file_path") or ""))
            if path.name == "SKILL.md":
                key = "Чтение · " + path.parent.name
    if key:
        agent["extras"][key] = agent["extras"].get(key,0) + 1

def note_prompt(agent, content, day, previous):
    if isinstance(content,list):
        content = " ".join(block["text"] for block in content
                           if isinstance(block,dict) and isinstance(block.get("text"),str))
    if isinstance(content,str):
        phrase = content.casefold().strip().rstrip(".!")
        if phrase in ("давай","продолжай","поправь","спасибо","continue","thanks","go ahead"):
            agent["phrases"][phrase] = agent["phrases"].get(phrase,0)+1
    if previous:
        agent["returns"] = max(agent["returns"],(day-previous).days)
    return day
