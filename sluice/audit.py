"""Audit trail. Every step is one JSON line, enough to reconstruct the run."""
from __future__ import annotations

import json
import time
from pathlib import Path


class AuditLog:
    def __init__(self, directory: Path, run_id: str | None = None):
        directory.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id or time.strftime("run-%Y%m%dT%H%M%S")
        self.path = directory / f"{self.run_id}.jsonl"
        self.seq = 0

    def write(self, kind: str, **fields) -> dict:
        self.seq += 1
        rec = {"seq": self.seq, "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "kind": kind, **fields}
        with self.path.open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    def replay(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(l) for l in self.path.read_text().splitlines() if l.strip()]
