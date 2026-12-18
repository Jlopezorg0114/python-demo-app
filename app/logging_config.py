"""Application logging: one JSON object per line, written to standard output.

Why JSON: log tools (Azure Monitor / Container insights, `kubectl logs | jq`)
can search fields like "status" or "path" instead of parsing text.
Why standard output: in containers, the platform collects stdout; the app
never writes log files.

Example line:
{"time": "2026-12-17T10:00:00.123Z", "level": "INFO", "logger": "app.requests",
 "message": "GET / 200", "method": "GET", "path": "/", "status": 200, "duration_ms": 1.4}
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

# Extra fields a log call may attach with logging.info(..., extra={...}).
EXTRA_FIELDS = ("method", "path", "status", "duration_ms", "client", "app_env", "version", "commit")


class JsonFormatter(logging.Formatter):
    """Formats a log record as a single JSON line."""

    def format(self, record: logging.LogRecord) -> str:
        created = datetime.fromtimestamp(record.created, UTC)
        entry = {
            "time": created.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in EXTRA_FIELDS:
            if hasattr(record, field):
                entry[field] = getattr(record, field)
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry)


def setup_logging(level: str) -> None:
    """Send every log (ours and the web server's) to stdout as JSON."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)

    # Uvicorn's own loggers: use our JSON handler instead of their text one.
    for name in ("uvicorn", "uvicorn.error"):
        uv = logging.getLogger(name)
        uv.handlers[:] = []
        uv.propagate = True
    # Requests are logged by our middleware (with timing), so turn off
    # uvicorn's separate access log to avoid duplicate lines.
    logging.getLogger("uvicorn.access").disabled = True
