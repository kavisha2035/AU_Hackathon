"""JSON persistence for a Case (review session, fields, inputs, conflicts, audit events).

Round-trips Decimal exactly (stored as strings), datetimes, enums, Paths, dataclasses, pydantic models.
Only classes from the `app.` package are ever re-instantiated on load, so a tampered file cannot name
an arbitrary class. The document registry persists itself (registry.json); this file is everything else.
Written atomically (temp file + replace). NOT encrypted: it holds exposure figures (CONFIDENTIAL)."""
from __future__ import annotations
import dataclasses, importlib, json, os
from datetime import datetime
from decimal import Decimal
from enum import Enum
from pathlib import Path
from pydantic import BaseModel

import re
STATE_FILE = "state.json"
CASE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def valid_case_id(case_id) -> bool:
    return isinstance(case_id, str) and bool(CASE_ID.fullmatch(case_id))
_EXCLUDE = {"registry"}


def _cls_name(o) -> str:
    return f"{type(o).__module__}:{type(o).__qualname__}"


def enc(o):
    if o is None or isinstance(o, (bool, int, float)):
        return o
    if isinstance(o, Enum):
        return {"$e": _cls_name(o), "v": o.value}
    if isinstance(o, str):
        return o
    if isinstance(o, Decimal):
        return {"$d": str(o)}
    if isinstance(o, datetime):
        return {"$dt": o.isoformat()}
    if isinstance(o, Path):
        return {"$p": str(o)}
    if isinstance(o, BaseModel):
        return {"$m": _cls_name(o), "v": {k: enc(getattr(o, k)) for k in type(o).model_fields}}
    if isinstance(o, dict):
        return {"$map": [[enc(k), enc(v)] for k, v in o.items()]}
    if isinstance(o, (list, tuple)):
        return {"$t": [enc(x) for x in o]} if isinstance(o, tuple) else [enc(x) for x in o]
    if isinstance(o, (set, frozenset)):
        return {"$s": [enc(x) for x in sorted(o, key=str)]}
    if hasattr(o, "__dict__") and type(o).__module__.startswith("app."):
        return {"$o": _cls_name(o), "v": {k: enc(v) for k, v in vars(o).items()}}
    raise TypeError(f"cannot persist {type(o)!r}")


def _cls(name: str):
    mod, qual = name.split(":")
    if not mod.startswith("app."):
        raise ValueError(f"refusing to load class outside app package: {name}")
    c = importlib.import_module(mod)
    for part in qual.split("."):
        c = getattr(c, part)
    return c


def dec(o):
    if isinstance(o, list):
        return [dec(x) for x in o]
    if not isinstance(o, dict):
        return o
    if "$d" in o: return Decimal(o["$d"])
    if "$dt" in o: return datetime.fromisoformat(o["$dt"])
    if "$p" in o: return Path(o["$p"])
    if "$e" in o: return _cls(o["$e"])(o["v"])
    if "$m" in o: return _cls(o["$m"]).model_validate({k: dec(v) for k, v in o["v"].items()})
    if "$map" in o: return {dec(k): dec(v) for k, v in o["$map"]}
    if "$t" in o: return tuple(dec(x) for x in o["$t"])
    if "$s" in o: return {dec(x) for x in o["$s"]}
    if "$o" in o:
        cls = _cls(o["$o"]); obj = cls.__new__(cls); obj.__dict__.update({k: dec(v) for k, v in o["v"].items()}); return obj
    raise ValueError(f"unrecognised persisted object: {list(o)[:3]}")


def save_case(case) -> Path:
    state = {k: enc(v) for k, v in vars(case).items() if k not in _EXCLUDE}
    path = Path(case.root) / STATE_FILE; tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    return path


def load_case(root: Path):
    from app.pipeline import Case
    state = json.loads((Path(root) / STATE_FILE).read_text(encoding="utf-8"))
    c = Case(state["case_id"], state["ipo_type"], Path(root))          # rebuilds the registry from registry.json
    for k, v in state.items():
        if k not in _EXCLUDE:
            setattr(c, k, dec(v))
    return c


def load_all(data_dir: Path) -> dict:
    out = {}
    for f in sorted(Path(data_dir).glob(f"*/{STATE_FILE}")):
        try:
            c = load_case(f.parent)
            if not valid_case_id(c.case_id) or c.case_id != f.parent.name:    # a tampered/misplaced state file is not loaded
                raise ValueError(f"case id {c.case_id!r} does not match its folder or is invalid")
            out[c.case_id] = c
        except Exception as e:                       # noqa: BLE001  a corrupt case must not stop the others loading
            print(f"warning: could not load {f}: {e}")
    return out
