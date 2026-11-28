"""Write state files in a way that cannot leave half a file behind.

The ledger and the plan state are tracked, so a truncated one is visible in
`git diff` — but that does not help the program, which then fails to parse its
own state on the next run and dies. Both are small and rewritten in full on
every change, which makes them the easy case: write beside the target, fsync,
then rename over it. `os.replace` is atomic on the same filesystem, so a reader
sees either the old file or the new one and never a partial write.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def write_json(path: Path, obj: Any, *, sort_keys: bool = False) -> None:
    """Replace `path` with `obj` as JSON, atomically.

    A crash mid-write leaves the original file intact and a stray .tmp beside it,
    which the next write overwrites. The alternative — truncate in place — loses
    the old contents *and* fails to produce the new ones, which is how a state
    file ends up empty rather than stale.
    """
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    text = json.dumps(obj, indent=2, sort_keys=sort_keys) + "\n"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
