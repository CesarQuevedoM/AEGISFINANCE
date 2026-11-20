"""Logging, retry, and small standard-library HTTP helpers."""
from __future__ import annotations

import json
import logging
import os
import random
import sys
import time
from functools import wraps
from pathlib import Path
from typing import Any, Callable, ParamSpec, TypeVar
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .models import LOGGER_NAME

P = ParamSpec("P")
R = TypeVar("R")


def configure_logging(log_dir: Path) -> Path:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "app.log"
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    resolved_log_path = str(log_path.resolve())
    for handler in logger.handlers[:]:
        if (
            getattr(handler, "_aegis_file", False)
            and getattr(handler, "_aegis_log_path", None) != resolved_log_path
        ):
            logger.removeHandler(handler)
            handler.close()
    if not any(
        getattr(handler, "_aegis_file", False)
        and getattr(handler, "_aegis_log_path", None) == resolved_log_path
        for handler in logger.handlers
    ):
        handler = logging.FileHandler(log_path, encoding="utf-8")
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s %(message)s"
        ))
        setattr(handler, "_aegis_file", True)
        setattr(handler, "_aegis_log_path", resolved_log_path)
        logger.addHandler(handler)
    if sys.stderr is not None and not any(
        getattr(handler, "_aegis_console", False) for handler in logger.handlers
    ):
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        setattr(handler, "_aegis_console", True)
        logger.addHandler(handler)
    return log_path


def retry_with_backoff(
    *,
    attempts: int = 3,
    base_delay: float = 0.25,
    max_delay: float = 3.0,
    exceptions: tuple[type[BaseException], ...] = (Exception,),
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Retry transient requests with capped exponential delay and full jitter."""
    if attempts < 1:
        raise ValueError("attempts debe ser >= 1")

    def decorate(func: Callable[P, R]) -> Callable[P, R]:
        @wraps(func)
        def wrapped(*args: P.args, **kwargs: P.kwargs) -> R:
            logger = logging.getLogger(LOGGER_NAME)
            for attempt in range(attempts):
                try:
                    return func(*args, **kwargs)
                except exceptions as exc:
                    if attempt + 1 == attempts:
                        logger.warning("%s falló tras %d intentos: %s",
                                       func.__name__, attempts, exc)
                        raise
                    ceiling = min(max_delay, base_delay * (2 ** attempt))
                    time.sleep(random.uniform(0.0, ceiling))
            raise RuntimeError("Estado de reintento inalcanzable")
        return wrapped
    return decorate


@retry_with_backoff(
    attempts=3,
    exceptions=(HTTPError, URLError, TimeoutError, OSError, ValueError),
)
def http_json(
    url: str,
    *,
    timeout: float = 4.0,
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
) -> Any:
    """Fetch JSON over HTTP(S); network and decoding failures remain explicit."""
    request_headers = {"Accept": "application/json", "User-Agent": "AegisFinance/1.0"}
    request_headers.update(headers or {})
    data = None
    method = "GET"
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
        method = "POST"
    request = Request(url, data=data, headers=request_headers, method=method)
    with urlopen(request, timeout=timeout) as response:
        status = getattr(response, "status", 200)
        if status >= 400:
            raise HTTPError(url, status, "HTTP error", response.headers, None)
        return json.loads(response.read().decode("utf-8-sig"))


def env_endpoint(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None
