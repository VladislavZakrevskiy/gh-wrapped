"""Общий контекст запуска: пути, год, логин, таймзона, источники."""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path


def _run(cmd, timeout=10):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              check=False).stdout.strip()
    except Exception:
        return ""


def system_tz():
    name = _run(["bash", "-lc", "readlink /etc/localtime | sed 's#.*zoneinfo/##'"])
    if name:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
        except Exception:
            pass
    return datetime.now().astimezone().tzinfo


def cwd_allowed(ctx, cwd):
    """Не берём чужие рабочие каталоги на общей машине."""
    if ctx.include_external or not cwd:
        return True
    text = str(cwd)
    home = str(ctx.home)
    if text == home or text.startswith(home + "/"):
        return True
    if text in ("/tmp", "/private/tmp", "/var/tmp"):
        return True
    if text.startswith("/tmp/") or text.startswith("/private/tmp/"):
        return True
    if text.startswith("/private/var/folders/") or text.startswith("/var/folders/"):
        return True
    return False


def parse_tz(value):
    if not value or value == "auto":
        return system_tz()
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(value)
    except Exception:
        raise SystemExit("Неизвестный часовой пояс")


@dataclass
class Ctx:
    year: int
    login: str
    name: str
    tz: object
    home: Path = field(default_factory=Path.home)
    data_dir: Path = field(default_factory=lambda: Path.home() / ".cache" / "gh-wrapped")
    enabled: dict = field(default_factory=dict)
    joined: str = ""
    include_external: bool = False
    refresh: bool = False
    redact: bool = True
    demo: bool = False

    @property
    def tz_name(self):
        return getattr(self.tz, "key", str(self.tz))

    @property
    def cache_dir(self):
        return self.data_dir / str(self.year) / self.login

    def source_path(self, name):
        paths = {
            "omp": self.home / ".omp" / "agent",
            "codex": self.home / ".codex" / "sessions",
            "claude": self.home / ".claude" / "projects",
            "cursor": self.home / ".cursor" / "ai-tracking" / "ai-code-tracking.db",
            "pi": self.home / ".pi/agent/sessions",
            "opencode": self.home / ".local/share/opencode/opencode.db",
            "gemini": self.home / ".gemini/tmp",
            "qwen": self.home / ".qwen/tmp",
        }
        return paths.get(name)

    def has(self, name):
        path = self.source_path(name)
        return path is not None and path.exists()
