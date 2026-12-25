"""三元可观测性基础设施：结构化单行 JSON 诊断日志 + AI 链路追踪（Langfuse / 本地 JSONL 双模）。"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
from typing import Any

_JSON_LOGGER = logging.getLogger("miaoban.structured")
if not _JSON_LOGGER.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    _JSON_LOGGER.addHandler(_handler)
    _JSON_LOGGER.setLevel(logging.INFO)
    _JSON_LOGGER.propagate = False

_SENSITIVE_KEYS = frozenset({"password", "token", "authorization", "api_key", "secret", "text", "content", "transcript"})


def _redact(fields: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in fields.items():
        if key.lower() in _SENSITIVE_KEYS:
            clean[key] = "[REDACTED]"
        elif isinstance(value, str):
            clean[key] = value[:240]
        elif isinstance(value, (int, float, bool)) or value is None:
            clean[key] = value
        else:
            clean[key] = str(value)[:240]
    return clean


def log_event(event: str, *, level: str = "info", **fields: Any) -> None:
    """输出单行 JSON 诊断日志（类似 Apeiron Pino 规范，绝不打印密钥或聊天正文）。"""
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "level": level,
        "event": event,
        **_redact(fields),
    }
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    if level == "error":
        _JSON_LOGGER.error(line)
    elif level == "warning":
        _JSON_LOGGER.warning(line)
    else:
        _JSON_LOGGER.info(line)


class AITracer:
    """AI 链路追踪器：配置 Langfuse 时上报云端/自托管 Langfuse，同时落盘每账号脱敏 traces.jsonl。"""

    def __init__(self, data_dir: Path):
        self.trace_path = data_dir / "traces.jsonl"
        self.langfuse_enabled = bool(
            os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
            and os.getenv("LANGFUSE_SECRET_KEY", "").strip()
        )
        self._langfuse = None
        if self.langfuse_enabled:
            try:
                from langfuse import Langfuse  # type: ignore

                self._langfuse = Langfuse()
            except Exception:
                self._langfuse = None

    def record_span(
        self,
        *,
        trace_id: str,
        name: str,
        kind: str,
        status: str,
        duration_ms: int,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        span = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "trace_id": trace_id[:64],
            "name": name[:80],
            "kind": kind[:32],
            "status": status[:32],
            "duration_ms": max(0, int(duration_ms)),
            "metadata": _redact(metadata or {}),
        }
        try:
            self.trace_path.parent.mkdir(parents=True, exist_ok=True)
            with self.trace_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(span, ensure_ascii=False) + "\n")
        except OSError:
            pass
        if self._langfuse is not None:
            try:
                self._langfuse.trace(
                    id=span["trace_id"],
                    name=span["name"],
                    metadata={"kind": span["kind"], "status": span["status"], **span["metadata"]},
                )
            except Exception:
                pass
        return span

    def recent(self, limit: int = 30) -> list[dict[str, Any]]:
        if not self.trace_path.is_file():
            return []
        try:
            lines = self.trace_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            return []
        items: list[dict[str, Any]] = []
        for line in reversed(lines[-max(1, min(limit, 100)):]):
            try:
                parsed = json.loads(line)
                if isinstance(parsed, dict):
                    items.append(parsed)
            except ValueError:
                continue
        return items
