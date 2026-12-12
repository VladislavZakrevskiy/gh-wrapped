#!/usr/bin/env python3
"""gh-wrapped: локальный сервер, сбор и экспорт открытки."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import compute
from collect import SOURCES, collect, load, load_pricing, save
from config import Ctx, parse_tz
from sources.github import identity

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
SCRIPTS = ("html2canvas.min.js", "fflate.min.js", "app.js")


class Progress:
    def __init__(self):
        self.lock = threading.Lock()
        self.stages = {sid: {"label": label, "state": "pending", "note": "", "seconds": None}
                       for sid, label, _ in SOURCES}
        self.stages = {k:dict(label=v,state="pending",note="") for k,v in
                       [("calendar","Календарь"),("development","PR и ревью"),("received","Звёзды"),("commits","Коммиты и файлы")]} | self.stages
        self.error = None
        self.finished = False
        self.data_version = 0
        self.started = time.time()

    def begin(self, sid, label):
        with self.lock:
            self.stages[sid].update(state="running", note="")

    def step(self, done, total, note=None):
        with self.lock:
            running = next((s for s in self.stages.values() if s["state"] == "running"), None)
            if running and total:
                running["note"] = note or f"{done}/{total}"

    def done(self, sid, agent, seconds):
        with self.lock:
            self.stages[sid].update(state="done", seconds=round(seconds, 1),
                                    note=f"{agent.get('sessions', 0)} сессий" if agent else "готово")

    def fail(self, sid, error):
        with self.lock:
            self.stages[sid].update(state="failed", note=str(error))

    def skip(self, sid, note):
        with self.lock:
            self.stages[sid].update(state="skipped", note=str(note))

    def finish(self):
        with self.lock:
            self.finished = True
            self.data_version += 1

    def snapshot(self, ctx):
        with self.lock:
            total = len(self.stages)
            done = sum(1 for s in self.stages.values() if s["state"] in ("done", "failed", "skipped"))
            running = sum(1 for s in self.stages.values() if s["state"] == "running")
            percent = min(0.99, (done + 0.5 * running) / total) if not self.finished else 1.0
            return {
                "login": ctx.login, "name": ctx.name, "year": ctx.year,
                "percent": round(percent, 3), "finished": self.finished,
                "error": self.error, "dataVersion": self.data_version,
                "elapsed": round(time.time() - self.started, 1),
                "stages": self.stages,
            }


def human_size(path: Path):
    total = 0
    count = 0
    if path.is_file():
        return path.stat().st_size, 1
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
                count += 1
        except OSError:
            continue
    return total, count


def fmt_bytes(n):
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024 or unit == "ТБ":
            return f"{n:.1f} {unit}" if unit != "Б" else f"{int(n)} {unit}"
        n /= 1024


def doctor(ctx: Ctx):
    print(f"gh-wrapped · {ctx.year} · {ctx.login} · {ctx.tz_name}")
    print(f"кэш: {ctx.cache_dir}\n")
    for sid, label, _ in SOURCES:
        path = ctx.source_path(sid)
        ok = path and path.exists()
        if not ok:
            print(f"  {label:<8} нет: {path}")
            continue
        size, count = human_size(path)
        raw = (load(ctx) or {}).get("agents", {}).get(sid) or {}
        span = f"{raw['first']} → {raw['last']}" if raw.get("first") else "ещё не считали"
        print(f"  {label:<8} {count:>6} файлов, {fmt_bytes(size):>8}, {span}")
    pricing = load_pricing()
    print(f"\nцен: {len(pricing.models) if pricing else 0} моделей, снапшот "
          f"{getattr(pricing, 'snapshot', '—')}")
    print("GitHub подключён через gh. Журналы агентов обрабатываются локально.")


def write_data_js(ctx: Ctx, data: dict | None):
    payload = "null" if data is None else json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return (f"window.WRAPPED = {payload};\n"
            f"window.WRAPPED_LIVE = true;\n")


def export_html(ctx: Ctx, out_path: Path):
    if ctx.demo:
        demo_path = ROOT / "demo" / "sample_data.json"
        if not demo_path.exists():
            raise SystemExit("нет demo/sample_data.json")
        data = json.loads(demo_path.read_text(encoding="utf-8"))
    else:
        data_path = ctx.cache_dir / "data.json"
        if not data_path.exists():
            raise SystemExit(f"нет {data_path}: сначала запусти сбор без --export")
        data = json.loads(data_path.read_text(encoding="utf-8"))
    meta = data.get("_meta", {})
    if not ctx.demo and not meta.get("commit_scan"):
        raise SystemExit("Обновился подсчёт файлов. Сначала запусти сбор без --export")
    if not ctx.demo and (meta.get("enabled") != ctx.enabled or
                         meta.get("include_external") != ctx.include_external or data.get("tz") != ctx.tz_name):
        raise SystemExit("data.json собран с другим набором источников; пересобери без --export")
    if not ctx.demo:
        data["name"] = "Ты"
        data.pop("login", None)
        data.pop("_meta", None)
        data.pop("extras", None)
        data.pop("localProjects", None)
        gh = data.get("github") or {}
        for key in ("incoming","outgoing","mutual","joined"):
            gh.pop(key,None)
        gh["projects"] = [[("Приватный проект" if hidden else name.split("/")[-1]),count,hidden]
                          for name,count,hidden in gh.get("projects",[])]
    index = (SITE / "index.html").read_text(encoding="utf-8")
    style = (SITE / "style.css").read_text(encoding="utf-8")
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    index = index.replace('<link rel="stylesheet" href="style.css">', f"<style>\n{style}\n</style>")
    index = index.replace('<script src="data.js"></script>',
                          f"<script>window.WRAPPED = {payload}; window.WRAPPED_LIVE = false;</script>")
    for name in SCRIPTS:
        script = (SITE / name).read_text(encoding="utf-8")
        index = index.replace(f'<script src="{name}"></script>', f"<script>\n{script}\n</script>")
    out_path.write_text(index, encoding="utf-8")
    print(f"экспорт: {out_path}")


def make_handler(ctx: Ctx, progress: Progress, demo: bool, runtime: dict):
    class Handler(BaseHTTPRequestHandler):
        def send(self, body, content_type, code=200):
            if isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            path = self.path.split("?")[0]
            if path == "/api/status":
                data = progress.snapshot(ctx)
                return self.send(json.dumps(data), "application/json")
            if path == "/data.js":
                if demo:
                    data = json.loads((ROOT / "demo/sample_data.json").read_text())
                else:
                    data = runtime.get("data")
                return self.send(write_data_js(ctx, data), "application/javascript")
            if path == "/":
                return self.send((SITE / "index.html").read_text(encoding="utf-8"), "text/html")
            name = path.lstrip("/")
            if name == "style.css" or name in SCRIPTS:
                return self.send((SITE / name).read_text(encoding="utf-8"),
                                 "text/css" if name.endswith(".css") else "application/javascript")
            self.send("not found", "text/plain", 404)

        def log_message(self, *args):
            pass

    return Handler


def run_collect(ctx: Ctx, progress: Progress, share_url=None, runtime=None):
    ctx.cache_dir.mkdir(parents=True, exist_ok=True)
    lock = open(ctx.cache_dir / ".lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        return _run_collect_locked(ctx, progress, share_url, runtime)
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def _run_collect_locked(ctx: Ctx, progress: Progress, share_url=None, runtime=None):
    for sid in progress.stages:
        if ctx.enabled.get(sid) is False:
            progress.skip(sid, "выключен")
    try:
        cached = None if ctx.refresh else load(ctx)
        if cached and (cached.get("meta") or {}).get("enabled") != ctx.enabled:
            cached = None
        if cached and (not cached["meta"].get("commit_scan")
                       or cached["meta"].get("include_external") != ctx.include_external
                       or cached["meta"].get("tz") != ctx.tz_name):
            cached = None
        if cached and cached.get("finished"):
            raw = cached
            for sid in progress.stages:
                if ctx.enabled.get(sid) is False:
                    progress.skip(sid, "выключен")
                elif sid in raw["completed"] or (raw.get("agents", {}).get(sid) or {}).get("present"):
                    progress.stages[sid].update(state="done", note="из кэша")
                else:
                    progress.skip(sid, "нет данных")
        else:
            def preview(raw):
                if runtime is not None:
                    runtime["data"] = compute.build(raw)
                    with progress.lock:
                        progress.data_version += 1
            raw = collect(ctx, progress, preview=preview, previous=cached)
            save(raw, ctx)
        pricing = load_pricing()
        data = compute.build(raw, pricing, share_url=share_url)
        ctx.cache_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=ctx.cache_dir, prefix="data.", suffix=".tmp",
                                         mode="w", encoding="utf-8", delete=False) as tmp:
            json.dump(data, tmp, ensure_ascii=False)
            name = tmp.name
        Path(name).replace(ctx.cache_dir / "data.json")
        if runtime is not None:
            runtime["data"] = data
        progress.finish()
        print(f"готово: {data['totals']['sessions']} сессий, "
              f"{data['totals']['tokens']['total']} токенов")
    except Exception as exc:
        progress.error = f"{type(exc).__name__}: {exc}"
        progress.finish()
        raise


def main():
    parser = argparse.ArgumentParser(description="Твой год на GitHub")
    parser.add_argument("--year", type=int, default=time.localtime().tm_year)
    parser.add_argument("--name")
    parser.add_argument("--tz", default="auto")
    parser.add_argument("--port", type=int, default=8643)
    parser.add_argument("--data-dir")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--doctor", action="store_true")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--export", metavar="PATH")
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("--redact", action="store_true", default=True)
    parser.add_argument("--sources", default="all",
                        help="all или список через запятую: github,omp,codex,claude,cursor,pi,opencode,gemini,qwen")
    parser.add_argument("--include-external", action="store_true")
    parser.add_argument("--share-url")
    args = parser.parse_args()

    if not 1970 <= args.year <= 9998:
        parser.error("Неверный год")
    try:
        user = {"login":"demo","name":"Аня"} if args.demo else identity()
    except RuntimeError as exc:
        parser.error(str(exc))
    login = user["login"]
    name = args.name or user.get("name") or login
    data_dir = Path(args.data_dir) if args.data_dir else Path.home() / ".cache" / "gh-wrapped"
    enabled = {sid: True for sid, _, _ in SOURCES}
    if args.sources != "all":
        wanted = {s.strip() for s in args.sources.split(",") if s.strip()}
        enabled = {sid: sid in wanted for sid, _, _ in SOURCES}
        if wanted - set(enabled) - {"github"}:
            parser.error("Неизвестный источник")
    ctx = Ctx(year=args.year, login=login, name=name, tz=parse_tz(args.tz),
              data_dir=data_dir, enabled=enabled, joined=user.get("createdAt",""),
              include_external=args.include_external, refresh=args.refresh,
              redact=args.redact, demo=args.demo)

    if args.export:
        return export_html(ctx, Path(args.export).expanduser())
    if args.doctor:
        return doctor(ctx)

    progress = Progress()
    runtime = {"data": None}
    if not args.demo:
        thread = threading.Thread(target=run_collect, args=(ctx, progress, args.share_url, runtime), daemon=True)
        thread.start()
    else:
        for stage in progress.stages.values():
            stage.update(state="skipped", note="демо")
        progress.finish()

    handler = make_handler(ctx, progress, args.demo, runtime)
    port = args.port
    for _ in range(20):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), handler)
            break
        except OSError:
            port += 1
    else:
        if not args.demo:
            thread.join()
            if progress.error:
                raise SystemExit(progress.error)
        out = Path(tempfile.mkdtemp()) / "gh-wrapped.html"
        export_html(ctx, out)
        if not args.no_open:
            webbrowser.open(out.as_uri())
        return
    url = f"http://127.0.0.1:{port}/"
    print(f"открываю {url}", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
