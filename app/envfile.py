"""Loads KEY=VALUE lines from a .env file into os.environ (never overrides variables already set). No dependencies."""
import os
from pathlib import Path


def load_env(path=None) -> list[str]:
    p = Path(path or os.environ.get("IPO_ENV_FILE", ".env"))
    if not p.is_file():
        return []
    done = []
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v
            done.append(k)
    return done
