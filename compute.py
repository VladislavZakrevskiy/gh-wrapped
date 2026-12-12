"""Считает data.json для сторис из raw.json."""
from __future__ import annotations

from collections import Counter

import pricing as pricing_mod
from datetime import date, datetime, timedelta

AGENTS = [
    ("pi", "Pi", "π"), ("gemini","Gemini","✨"), ("qwen","Qwen","⭐"), ("opencode","OpenCode","🔧"),
    ("omp", "OMP", "🐙"),
    ("codex", "Codex", "🦾"),
    ("claude", "Claude", "🎻"),
    ("cursor", "Cursor", "🖱"),
]
MONTHS = ["янв", "фев", "мар", "апр", "май", "июн",
          "июл", "авг", "сен", "окт", "ноя", "дек"]
PERSONAS = [
    ("octopus", "🐙", "Спрут-оркестратор", 0.5, "subagents_per_session",
     "Держишь несколько панелей сразу и раздаёшь задачи субагентам."),
    ("night", "🦉", "Полуночный диспетчер", 0.22, "night_share",
     "Офис гаснет — ты оживаешь. Ночь — твоя рабочая смена."),
    ("lark", "🐦", "Ранняя пташка", 0.15, "morning_share",
     "До стендапа уже влито: утро — самый продуктивный час."),
    ("dj", "🎧", "Диджей панелей", 7.0, "agents_and_tools",
     "Переключаешь агентов и инструменты, как треки."),
    ("chronicler", "🧵", "Летописец", 4000.0, "turns",
     "Каждый разговор — глава. Агенты у тебя многословны."),
    ("librarian", "📚", "Библиотекарь", 30000.0, "read",
     "Сначала читаешь, потом правишь: контекст решает."),
    ("cloud", "☁️", "Облачный меценат", 4e10, "tokens",
     "Токены уходят в облако, идеи остаются."),
    ("santa", "🎅", "Дед Мороз", 3000.0, "files",
     "Много подарков в диффах: файлы, строки, правки."),
    ("nutcracker", "🤖", "Щелкунчик", 15000.0, "bash",
     "Терминал — твой главный инструмент."),
    ("marathon", "🐧", "Марафонец", 150.0, "active_days",
     "Почти каждый день с агентом. Без выходных."),
    ("polyglot", "🎭", "Полиглот", 8.0, "models",
     "Пробуешь всё: от GPT до GLM и DeepSeek."),
    ("cartographer", "🗺", "Картограф", 20.0, "projects",
     "Много проектов и контекстов — и всё под контролем."),
]


def _streak(days):
    best = cur = 0
    prev = None
    for day in sorted(days):
        try:
            d = date.fromisoformat(day)
        except ValueError:
            continue
        if prev and (d - prev).days == 1:
            cur += 1
        else:
            cur = 1
        best = max(best, cur)
        prev = d
    return best


def _sum_tokens(agent):
    return int((agent.get("tokens") or {}).get("total") or 0)


def _metric(name, totals, hours, tools, models, agents, github):
    total_hours = sum(hours) or 1
    sessions = totals["sessions"] or 1
    if name == "subagents_per_session":
        return (totals["subagents"] or 0) / sessions
    if name == "night_share":
        return (sum(hours[:6]) + hours[23]) / total_hours
    if name == "morning_share":
        return sum(hours[5:9]) / total_hours
    if name == "agents_and_tools":
        return len([a for a in agents.values() if a.get('present')]) + min(10, len([t for t, c in tools.items() if c]))
    if name == "turns":
        return totals["turns"]
    if name == "read":
        return tools.get("read", 0) or tools.get("grep", 0)
    if name == "tokens":
        return totals["tokens"]["total"]
    if name == "files":
        return totals["files"]
    if name == "bash":
        return tools.get("bash", 0)
    if name == "active_days":
        return totals["activeDays"]
    if name == "models":
        return len([m for m in models if m.get("tokens")])
    if name == "projects":
        return totals.get("projects", 0)
    return 0


def _badge(badge_id, emoji, title, value, levels, about):
    level = sum(1 for threshold in levels if value >= threshold)
    goal = next((threshold for threshold in levels if value < threshold), levels[-1])
    return {
        "id": badge_id, "emoji": emoji, "title": title, "value": value,
        "levels": levels, "level": level, "goal": goal, "about": about,
    }


def build(raw, pricing=None, *, share_url=None):
    meta = raw.get("meta") or {}
    agents_raw = raw.get("agents") or {}
    if pricing is not None:
        for agent in agents_raw.values():
            if agent.get("present"):
                agent["pricing"] = pricing_mod.estimate(agent, pricing)
    year = int(meta.get("year") or datetime.now().year)
    login = meta.get("login") or "unknown"
    name = meta.get("name") or login

    present = []
    for aid, label, emoji in AGENTS:
        agent = agents_raw.get(aid) or {}
        if agent.get("present"):
            present.append((aid, label, emoji, agent))

    totals = {
        "sessions": 0, "turns": 0, "subagents": 0,
        "tokens": {"input": 0, "output": 0, "cache_read": 0,
                   "cache_write": 0, "total": 0},
        "logged": 0.0, "estimated": 0.0, "pricing_tokens": 0,
        "files": 0, "added": 0, "deleted": 0,
    }
    months = [{"month": i + 1, "sessions": 0, "turns": 0} for i in range(12)]
    days = {}
    hours = [0] * 24
    tools = Counter()
    tool_errors = 0
    model_rows = {}
    projects = Counter()
    auto = {"sessions": 0, "subagents": 0, "calls": None, "tokens": None, "cost": None}
    logged_cost = 0.0
    logged_seen = False
    estimated_cost = 0.0
    pricing_tokens = 0
    pricing_seen = False
    priced_total = 0.0
    coverage_tokens = 0.0

    for aid, label, emoji, agent in present:
        if aid == "cursor" and not int(agent.get("turns") or 0):
            continue
        totals["sessions"] += int(agent.get("sessions") or 0)
        totals["turns"] += int(agent.get("turns") or 0)
        totals["subagents"] += int(agent.get("subagents") or 0)
        token = agent.get("tokens") or {}
        for key in totals["tokens"]:
            totals["tokens"][key] += int(token.get(key) or 0)
        changes = agent.get("changes") or {}
        totals["files"] += int(changes.get("files") or 0)
        totals["added"] += int(changes.get("added") or 0)
        totals["deleted"] += int(changes.get("deleted") or 0)
        est = (agent.get("pricing") or {}).get("usd")
        if est is not None:
            pricing_seen = True
            priced_total += float(est)
            coverage_tokens += float((agent.get("pricing") or {}).get("coverage") or 0) * _sum_tokens(agent)
        if agent.get("cost") is not None:
            logged_cost += float(agent["cost"])
            logged_seen = True
            estimated_cost += float(agent["cost"])
        elif est is not None:
            estimated_cost += float(est)
        tool_errors += int(agent.get("tool_errors") or 0)
        for key, count in (agent.get("tools") or {}).items():
            tools[key] += int(count)
        for key, count in (agent.get("projects") or {}).items():
            projects[key] += int(count)
        for key, slot in (agent.get("months") or {}).items():
            try:
                idx = int(key.split("-")[1]) - 1
            except (IndexError, ValueError):
                continue
            if 0 <= idx < 12:
                months[idx]["sessions"] += int(slot.get("sessions") or 0)
                months[idx]["turns"] += int(slot.get("turns") or 0)
        for key, slot in (agent.get("days") or {}).items():
            slot2 = days.setdefault(key, {"sessions": 0, "turns": 0, "tools": 0, "tokens": 0})
            for metric in slot2:
                slot2[metric] += int((slot or {}).get(metric) or 0)
        for i, count in enumerate(agent.get("hours") or []):
            if 0 <= i < 24:
                hours[i] += int(count)
        for key, slot in (agent.get("models") or {}).items():
            row = model_rows.setdefault(key, {
                "id": key, "calls": 0, "tokens": 0, "cost": 0.0, "exact": False,
            })
            row["calls"] += int(slot.get("calls") or 0)
            token_count = sum(int(slot.get(k) or 0) for k in
                              ("input", "output", "cache_read", "cache_write"))
            row["tokens"] += token_count
        auto["subagents"] += int(agent.get("subagents") or 0)
        if aid == "omp":
            auto["sessions"] += int(agent.get("auto_sessions") or 0)
        for key, est_model in ((agent.get("pricing") or {}).get("by_model") or {}).items():
            if key in model_rows:
                model_rows[key]["cost"] += float(est_model.get("usd") or 0)
                model_rows[key]["exact"] = bool(est_model.get("exact"))

    totals["logged"] = round(logged_cost, 2) if logged_seen else None
    totals["estimated"] = round(estimated_cost, 2) if estimated_cost else None
    totals["pricing_coverage"] = (
        round(coverage_tokens / totals["tokens"]["total"], 3)
        if pricing_seen and totals["tokens"]["total"] else None
    )
    active_days = set(days)
    totals["activeDays"] = len(active_days)
    totals["streak"] = _streak(active_days)
    totals["projects"] = len([p for p, c in projects.items() if p != "other"])
    totals["toolErrors"] = tool_errors

    cast = []
    total_share_base = sum(int(a.get("turns") or 0) for _, _, _, a in present) or 1
    for aid, label, emoji, agent in present:
        if aid == "cursor" and not int(agent.get("turns") or 0):
            continue
        turns = int(agent.get("turns") or 0)
        share = turns / total_share_base if total_share_base else 0
        cast.append({
            "id": aid, "label": label, "emoji": emoji, "present": True,
            "sessions": int(agent.get("sessions") or 0),
            "turns": turns,
            "tokens": _sum_tokens(agent),
            "cost": agent.get("cost"),
            "share": round(share, 4),
            "first": agent.get("first"), "last": agent.get("last"),
        })
    present_ids = {c["id"] for c in cast}
    agents_map = {c["id"]: c for c in cast}
    for aid, label, emoji in AGENTS:
        if aid not in present_ids:
            agents_map[aid] = {"id": aid, "label": label, "emoji": emoji,
                               "present": False, "sessions": 0, "turns": 0,
                               "tokens": 0, "cost": None, "share": 0,
                               "first": None, "last": None}

    model_list = sorted(model_rows.values(), key=lambda m: m["tokens"], reverse=True)
    total_model_tokens = sum(m["tokens"] for m in model_list) or 1
    for row in model_list:
        row["share"] = round(row["tokens"] / total_model_tokens, 4)

    coverage_sources = []
    for sid, label, _ in AGENTS:
        c = (meta.get("coverage") or {}).get(sid)
        if c:
            coverage_sources.append({"id": sid, "label": label,
                                     "first": c.get("first"), "last": c.get("last"),
                                     "present": True})
    first_days = [c["first"] for c in coverage_sources if c.get("first")]
    last_days = [c["last"] for c in coverage_sources if c.get("last")]
    coverage = {
        "sources": coverage_sources,
        "partial": bool(first_days and min(first_days) > f"{year}-01-01"),
        "first": min(first_days) if first_days else None,
        "last": max(last_days) if last_days else None,
    }

    github = raw.get("github") or None
    if github:
        github = dict(github)
        by_repo, hidden = {}, set()
        for name, dates, private in github.pop("projectDays", []) + github.pop("commitDays", []):
            by_repo.setdefault(name, set()).update(dates)
            if private:
                hidden.add(name)
        github["projects"] = sorted([[name,len(dates),name in hidden] for name,dates in by_repo.items()],
                                    key=lambda item:-item[1])[:5]
        github["activity"] = sorted(set().union(*by_repo.values()))
        if "commitHours" in github:
            github["hours"] = [a+b for a,b in zip(github.get("hours", [0]*24), github.pop("commitHours"))]
        if "commits" not in github and "profileCommits" in github:
            github.update(commits=github["profileCommits"], repos=github["profileRepos"])
    totals_for_metric = {
        "sessions": totals["sessions"], "turns": totals["turns"],
        "subagents": totals["subagents"], "tokens": totals["tokens"],
        "files": totals["files"], "activeDays": totals["activeDays"],
        "projects": totals["projects"],
    }
    values = {name: _metric(name, totals_for_metric, hours, tools,
                            model_list, agents_map, github)
              for _, _, _, _, name, _ in PERSONAS}
    ranked = []
    for pid, emoji, title, threshold, metric, about in PERSONAS:
        score = values[metric] / threshold if threshold else 0
        ranked.append({"id": pid, "emoji": emoji, "title": title,
                       "score": round(score, 3), "about": about})
    ranked.sort(key=lambda p: p["score"], reverse=True)
    persona = ranked[0]
    others = [p for p in ranked[1:] if p["score"] >= 0.35][:3]
    if persona["score"] <= 0:
        persona = {"id": "elf", "emoji": "🧝", "title": "Эльф-мастер",
                   "score": 0, "about": "Год только начинается: агенты уже рядом."}

    levels = {
        "night": [50, 150, 400], "early": [30, 80, 200], "streak": [7, 30, 90],
        "turns": [100, 1000, 4000], "subagents": [100, 800, 3000],
        "agents": [2, 3, 4], "read": [1000, 10000, 30000],
        "bash": [500, 5000, 15000], "grep": [300, 3000, 10000],
        "edit": [500, 5000, 12000], "tokens": [1e9, 1e10, 4e10],
        "models": [3, 5, 8], "growth": [1.5, 2, 3],
        "ai": [20, 50, 70],
    }
    h1 = sum(m["sessions"] for m in months[:6])
    h2 = sum(m["sessions"] for m in months[6:])
    growth = (h2 / h1) if h1 else 0
    ai_share = (github or {}).get("aiShare") if github else None
    badge_values = [
        _badge("night", "🌙", "Ночная смена", sum(hours[:6]) + hours[23], levels["night"], "События после 23:00"),
        _badge("early", "🌞", "Ранний старт", sum(hours[5:9]), levels["early"], "События до 9:00"),
        _badge("streak", "🔥", "Серия", totals["streak"], levels["streak"], "Дней подряд"),
        _badge("chronicler", "📜", "Летописец", totals["turns"], levels["turns"], "Ходы с агентами"),
        _badge("orchestrator", "🎮", "Оркестратор", totals["subagents"], levels["subagents"], "Субагенты"),
        _badge("dj", "🎧", "Диджей панелей", len([c for c in cast if c["present"]]), levels["agents"], "Агентов сразу"),
        _badge("reader", "📚", "Читатель", tools.get("read", 0), levels["read"], "Вызовы read"),
        _badge("terminal", "💻", "Терминал", tools.get("bash", 0), levels["bash"], "Вызовы bash"),
        _badge("explorer", "🔍", "Следопыт", tools.get("grep", 0), levels["grep"], "Поиски"),
        _badge("editor", "✍️", "Редактор", tools.get("edit", 0), levels["edit"], "Правки"),
        _badge("millionaire", "🪙", "Токен-миллионер", totals["tokens"]["total"], levels["tokens"], "Токены"),
        _badge("polyglot", "🎭", "Полиглот", len([m for m in model_list if m["tokens"]]), levels["models"], "Модели"),
        _badge("boost", "🚀", "Разгон", round(growth, 2), levels["growth"], "Рост сессий во 2-м полугодии"),
    ]
    if ai_share is not None:
        badge_values.append(_badge("pair", "🤝", "В паре с ИИ", ai_share, levels["ai"], "PR с меткой ИИ"))
    stars = sum(b["level"] for b in badge_values)
    badge_values.append(_badge("collector", "🏆", "Коллекция", stars,
                               [5, 10, 15], "Звёзд собрано"))
    stars = sum(b["level"] for b in badge_values)

    months_out = [{"month": m["month"], "sessions": m["sessions"], "turns": m["turns"]}
                  for m in months]
    top_month = max(months_out, key=lambda m: m["sessions"]) if months_out else None

    extras = Counter()
    phrases = Counter()
    longest_break = 0
    for agent in agents_raw.values():
        extras.update(agent.get("extras",{}))
        phrases.update(agent.get("phrases",{}))
        longest_break = max(longest_break,agent.get("returns",0))
    timing = parallelism((agents_raw.get("codex") or {}).get("intervals",[]), year, meta.get("tz"))
    share_text = f"Мой {year} на GitHub"
    if github:
        github["matchingProjects"] = sum("github:"+name.lower() in projects for name in by_repo)
        github["sharedDays"] = len(set(github.get("activity",[])) & {d for d,v in days.items() if v["turns"]})
        github["streak"] = _streak(github.get("days",{}))
        summary = [("Коммиты","commits"),("Принято PR","merged"),("Ревью","reviews")]
        share_text += "".join(f"\n{title} — {github[key]}" for title,key in summary if key in github)
        gh_badges = [_badge(key, emoji, title, github[key], levels, title)
                     for key,emoji,title,levels in [
                         ("commits","🌱","Коммиты",[1,100,1000]),
                         ("merged","🚀","Принятые PR",[1,10,100]),
                         ("reviewed","👀","Ревью чужих PR",[1,10,100]),
                         ("stars","⭐","Звёзды проектам",[1,10,100])]
                     if key in github]
        badge_values = (gh_badges + (badge_values if totals["sessions"] else []))[:15]
        stars = sum(b["level"] for b in badge_values)
        if not totals["sessions"]:
            others = []
            persona = None
            if gh_badges and max(b["level"] for b in gh_badges):
                badge = max(gh_badges, key=lambda b:b["level"])
                title = {"commits":"Автор","merged":"Автор изменений","reviewed":"Ревьюер","stars":"Коллекционер"}
                persona = dict(id=badge["id"], title=title[badge["id"]], emoji=badge["emoji"], about=badge["title"])
    if totals["sessions"]:
        share_text += f"\nСессии с агентами — {totals['sessions']}"
    if share_url:
        share_text += "\n" + share_url

    return {
        "_meta": {"commit_scan": meta.get("commit_scan"), "login": login, "year": year,
                  "enabled": meta.get("enabled"), "include_external": meta.get("include_external"),
                  "pricing": meta.get("pricing_snapshot")},
        "login": login, "name": name, "year": year,
        "tz": meta.get("tz"), "generatedAt": meta.get("generated_at"),
        "asof": (meta.get("generated_at") or "")[:10],
        "coverage": coverage,
        "totals": {
            "sessions": totals["sessions"], "turns": totals["turns"],
            "activeDays": totals["activeDays"], "streak": totals["streak"],
            "tokens": totals["tokens"],
            "cost": {"logged": totals["logged"],
                     "estimated": totals["estimated"],
                     "priced": round(priced_total, 2) if pricing_seen else None,
                     "coverage": totals["pricing_coverage"]},
            "files": totals["files"], "added": totals["added"],
            "deleted": totals["deleted"], "toolErrors": totals["toolErrors"],
        },
        "agents": agents_map,
        "months": months_out,
        "topMonth": top_month,
        "days": days,
        "hours": hours,
        "tools": [{"name": k, "count": v} for k, v in tools.most_common(10)],
        "models": model_list[:8],
        "auto": auto,
        "partial": "completed" in raw and not raw.get("finished"),
        "phrases": phrases.most_common(3), "longestBreak": longest_break,
        "github": github, "extras": extras.most_common(6), "timing": timing,
        "persona": persona,
        "personas": others,
        "badges": badge_values,
        "stars": stars,
        "shareUrl": share_url,
        "shareText": share_text,
    }


def parallelism(intervals, year, timezone):
    from config import parse_tz
    tz = parse_tz(timezone)
    lower = datetime(year,1,1,tzinfo=tz).timestamp()
    upper = datetime(year+1,1,1,tzinfo=tz).timestamp()
    changes = Counter()
    for start, end in intervals:
        start, end = max(lower,start), min(upper,end)
        if start < end:
            changes[start] += 1
            changes[end] -= 1
    if not changes:
        return None
    peak = total = active = elapsed = overlap = 0
    previous = lower
    for stamp, change in sorted(changes.items()):
        seconds = stamp - previous
        if active:
            total += active * seconds
            elapsed += seconds
            if active > 1:
                overlap += seconds
            if active > peak:
                peak = active
                when = previous
        active += change
        previous = stamp
    window = sorted((start,end) for start,end in intervals if start <= when < end)
    return dict(peak=peak, total=total, elapsed=elapsed, overlap=overlap,
                when=datetime.fromtimestamp(when,tz).strftime("%d.%m в %H:%M"),
                lanes=[[start-when,end-when] for start,end in window[:8]])
