"""Сбор всех источников в raw.json."""
from __future__ import annotations

import json
import tempfile
import time
from functools import partial
from datetime import datetime
from pathlib import Path

import pricing as pricing_mod
from config import Ctx
from sources import github, extra, claude, codex, cursor, omp

SOURCES = [
    ("omp", "OMP", omp.scan),
    ("codex", "Codex", codex.scan),
    ("claude", "Claude", claude.scan),
    ("cursor", "Cursor", cursor.scan),
    ("pi", "Pi", partial(extra.scan, client="pi")),
    ("opencode", "OpenCode", partial(extra.scan, client="opencode")),
    ("gemini", "Gemini CLI", partial(extra.scan, client="gemini")),
    ("qwen", "Qwen Code", partial(extra.scan, client="qwen")),
]


def load_pricing():
    root = Path(__file__).resolve().parent
    for name in ("pricing.json", "pricing.yaml"):
        path = root / name
        if path.exists():
            try:
                return pricing_mod.load(path)
            except Exception:
                continue
    return None


def collect(ctx: Ctx, progress=None, pricing=None, preview=None, previous=None) -> dict:
    pricing = pricing or load_pricing()
    raw = {
        "meta": {
            "commit_scan": True,
            "include_external": ctx.include_external,
            "login": ctx.login,
            "name": ctx.name,
            "year": ctx.year,
            "tz": ctx.tz_name,
            "generated_at": datetime.now(ctx.tz).isoformat(timespec="seconds"),
            "pricing_snapshot": getattr(pricing, "snapshot", None),
            "enabled": dict(ctx.enabled) if ctx.enabled else {sid: True for sid, _, _ in SOURCES},
            "sources": {},
            "coverage": {},
        },
        "agents": {},
        "github": {"joined":ctx.joined},
        "completed": [],
    }
    steps = [
        ("calendar", "Календарь", github.calendar),
        ("development", "PR и ревью", github.development),
        ("received", "Звёзды", github.received),
        ("commits", "Коммиты и файлы", partial(github.commits, progress=progress)),
    ]
    if previous:
        raw["github"] = previous["github"]
        raw["completed"] = previous["completed"]
    for sid, label, fetch in steps:
        if sid in raw["completed"]:
            progress.skip(sid, "из кэша")
        else:
            progress.begin(sid,label)
            try:
                raw["github"].update(fetch(ctx))
            except Exception as exc:
                progress.fail(sid, str(exc) if isinstance(exc, RuntimeError) else "Ошибка данных GitHub")
                continue
            raw["completed"].append(sid)
            progress.done(sid,{},0)
            save(raw,ctx)
        if preview:
            preview(raw)
    failed = False
    for sid, label, scan in SOURCES:
        if ctx.enabled.get(sid) is False:
            continue
        if progress:
            progress.begin(sid, label)
        started = time.time()
        try:
            agent = scan(ctx, progress) if sid in ("omp","cursor","codex","claude") else scan(ctx)
        except Exception as exc:  # источник не должен ронять остальные
            failed = True
            if progress:
                progress.fail(sid, type(exc).__name__)
            continue
        if agent.get("present"):
            raw["meta"]["sources"][sid] = True
            raw["meta"]["coverage"][sid] = {"first": agent.get("first"), "last": agent.get("last")}
        if pricing and agent.get("present"):
            agent["pricing"] = pricing_mod.estimate(agent, pricing)
        raw["agents"][sid] = agent
        if progress and not agent.get("present"):
            progress.skip(sid, "нет данных")
        elif progress:
            progress.done(sid, agent, time.time() - started)
    raw["finished"] = not failed and len(raw["completed"]) == len(steps)
    return raw


def save(raw: dict, ctx: Ctx):
    ctx.cache_dir.mkdir(parents=True, exist_ok=True)
    path = ctx.cache_dir / "raw.json"
    with tempfile.NamedTemporaryFile(dir=ctx.cache_dir, prefix="raw.", suffix=".tmp",
                                     mode="w", encoding="utf-8", delete=False) as tmp:
        json.dump(raw, tmp, ensure_ascii=False)
        name = tmp.name
    Path(name).replace(path)
    return path


def load(ctx: Ctx):
    path = ctx.cache_dir / "raw.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return None
    return None
