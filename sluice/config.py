"""Settings, loaded from .env next to the repo root."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env(path: Path) -> dict:
    out = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


@dataclass
class Settings:
    model: str
    api_base: str
    api_key: str
    budget_monthly: float
    per_merchant_limit: float
    approval_threshold: float
    allowlist: list[str]
    stop_file: Path
    step_delay: float = 0.0
    root: Path = field(default_factory=lambda: ROOT)

    @property
    def inbox(self) -> Path:
        return self.root / "inbox"

    @property
    def audit_dir(self) -> Path:
        return self.root / "audit"


def load_settings(env_path: Path | None = None) -> Settings:
    env = _load_env(env_path or (ROOT / ".env"))
    env = {**env, **{k: v for k, v in os.environ.items() if k.startswith("SLUICE_")}}
    allow = [m.strip() for m in env.get("SLUICE_ALLOWLIST", "").split(",") if m.strip()]
    return Settings(
        model=env.get("SLUICE_MODEL", "deepseek/deepseek-v4.1-flash"),
        api_base=env.get("SLUICE_API_BASE", "https://cloud-api.near.ai/v1"),
        api_key=env.get("SLUICE_API_KEY", ""),
        budget_monthly=float(env.get("SLUICE_BUDGET_MONTHLY", "50")),
        per_merchant_limit=float(env.get("SLUICE_PER_MERCHANT_LIMIT", "15")),
        approval_threshold=float(env.get("SLUICE_APPROVAL_THRESHOLD", "5")),
        allowlist=allow,
        stop_file=ROOT / env.get("SLUICE_STOP_FILE", ".sluice-stop"),
        step_delay=float(env.get("SLUICE_STEP_DELAY", "0")),
    )
