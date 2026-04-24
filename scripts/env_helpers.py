#!/usr/bin/env python3

import os
import random
import sys
import time
from pathlib import Path
from typing import Callable, TypeVar


T = TypeVar("T")

DEFAULT_ENV = {
    "SCOUT_MODEL": "gemini-3.1-flash-lite-preview",
    "EXEC_MODEL": "gemini-3-flash-preview",
    "DRY_RUN": "0",
    "APPLY_THRESHOLD": "0.70",
    "MANUAL_APPROVAL": "0",
}


def load_dotenv(vault_root: Path) -> None:
    env_path = vault_root / ".env"
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def apply_default_env() -> None:
    for key, value in DEFAULT_ENV.items():
        os.environ.setdefault(key, value)


def load_runtime_env(vault_root: Path) -> None:
    load_dotenv(vault_root)
    apply_default_env()


def env_flag(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def retry_with_backoff(
    label: str,
    operation: Callable[[], T],
    attempts: int = 3,
    min_delay: float = 5.0,
    max_delay: float = 10.0,
) -> T:
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return operation()
        except Exception as exc:
            last_exc = exc
            if attempt >= attempts:
                break
            delay = random.uniform(min_delay, max_delay)
            print(
                f"[retry] {label} failed on attempt {attempt}/{attempts}: {exc}. "
                f"Retrying in {delay:.1f}s.",
                file=sys.stderr,
            )
            time.sleep(delay)
    assert last_exc is not None
    raise last_exc
