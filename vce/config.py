"""Config loading: config.yaml with ${ENV_VAR} substitution, secrets from .env / environment."""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
_VAR = re.compile(r"\$\{([A-Z0-9_]+)\}")


def _subst(value: Any) -> Any:
    if isinstance(value, str):
        return _VAR.sub(lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, dict):
        return {k: _subst(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_subst(v) for v in value]
    return value


@lru_cache(maxsize=1)
def load(path: str | Path | None = None) -> dict[str, Any]:
    load_dotenv(ROOT / ".env")
    cfg_path = Path(path) if path else ROOT / "config.yaml"
    return _subst(yaml.safe_load(cfg_path.read_text()))


def env(name: str, default: str = "") -> str:
    load_dotenv(ROOT / ".env")
    return os.environ.get(name, default).strip()


def data_dir(sub: str) -> Path:
    d = ROOT / load()["project"]["work_dir"] / sub
    d.mkdir(parents=True, exist_ok=True)
    return d
