"""Logging, request IDs and optional Sentry.

* ``FIN_AI_LOG_FORMAT=json`` switches to one-JSON-object-per-line logs that
  log platforms can index; the default is readable text.
* Every request gets an ``X-Request-ID`` (incoming value reused, otherwise
  generated) that appears in each log line and in the response headers.
* ``FIN_AI_SENTRY_DSN`` turns on Sentry error reporting if ``sentry-sdk`` is
  installed (see backend/requirements-optional.txt).
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import time
import uuid

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
access_logger = logging.getLogger("finace.access")


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        for key in ("method", "path", "status", "duration_ms"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


_configured = False


def configure_logging() -> None:
    global _configured
    if _configured:
        return
    _configured = True
    level = os.getenv("FIN_AI_LOG_LEVEL", "INFO").upper()
    handler = logging.StreamHandler()
    handler.addFilter(_RequestIdFilter())
    if os.getenv("FIN_AI_LOG_FORMAT", "").lower() == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s [%(request_id)s] %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers = [h for h in root.handlers if not getattr(h, "_finace", False)]
    handler._finace = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(level)
    _init_sentry()


def _init_sentry() -> None:
    dsn = os.getenv("FIN_AI_SENTRY_DSN", "").strip()
    if not dsn:
        return
    try:
        import sentry_sdk
    except ImportError:
        logging.getLogger(__name__).warning("FIN_AI_SENTRY_DSN is set but sentry-sdk is not installed.")
        return
    sentry_sdk.init(
        dsn=dsn,
        traces_sample_rate=float(os.getenv("FIN_AI_SENTRY_TRACES", "0.05") or 0),
        send_default_pii=False,
        environment=os.getenv("FIN_AI_ENV", "development"),
    )


class RequestContextMiddleware:
    """Pure ASGI middleware: request IDs + one access-log line per request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode("latin-1")
        request_id = incoming[:64] if incoming.replace("-", "").isalnum() else uuid.uuid4().hex[:16]
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = {"code": 500}

        async def send_with_id(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                headers = list(message.get("headers") or [])
                headers.append((b"x-request-id", request_id.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            duration = round((time.perf_counter() - started) * 1000, 1)
            if scope.get("path") not in ("/health",):
                access_logger.info(
                    "%s %s -> %s (%sms)", scope.get("method"), scope.get("path"), status["code"], duration,
                    extra={"method": scope.get("method"), "path": scope.get("path"),
                           "status": status["code"], "duration_ms": duration},
                )
            request_id_var.reset(token)
