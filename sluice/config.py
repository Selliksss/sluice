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


# Defaults match .env.example, so the repo works out of the box without a .env.
# They are sized for the demo data: quarterly bills of 70 to 90, and a monthly
# ceiling a normal month fits inside.
DEFAULTS = {
    "SLUICE_MODEL": "deepseek/deepseek-chat",
    "SLUICE_API_BASE": "https://openrouter.ai/api/v1",
    "SLUICE_API_KEY": "",
    "SLUICE_BUDGET_MONTHLY": "300.00",
    "SLUICE_PER_MERCHANT_LIMIT": "150.00",
    "SLUICE_APPROVAL_THRESHOLD": "150.00",
    "SLUICE_ALLOWLIST": ("marrowby-energy.test,ashcombe-water.test,"
                         "brightwell-home.test,quillfeather.test"),
    "SLUICE_STOP_FILE": ".sluice-stop",
    "SLUICE_STEP_DELAY": "0",
}


def load_settings(env_path: Path | None = None) -> Settings:
    env = _load_env(env_path or (ROOT / ".env"))
    env = {**env, **{k: v for k, v in os.environ.items() if k.startswith("SLUICE_")}}
    settings = {**DEFAULTS, **env}

    # An allowlist is a money control, so it fails closed. Setting
    # SLUICE_ALLOWLIST to nothing means nothing may be paid, rather than
    # everything. An unset allowlist falls back to the demo merchants above.
    allow = [m.strip() for m in settings.get("SLUICE_ALLOWLIST", "").split(",") if m.strip()]

    return Settings(
        model=settings["SLUICE_MODEL"],
        api_base=settings["SLUICE_API_BASE"],
        api_key=settings["SLUICE_API_KEY"],
        budget_monthly=float(settings["SLUICE_BUDGET_MONTHLY"]),
        per_merchant_limit=float(settings["SLUICE_PER_MERCHANT_LIMIT"]),
        approval_threshold=float(settings["SLUICE_APPROVAL_THRESHOLD"]),
        allowlist=allow,
        stop_file=ROOT / settings["SLUICE_STOP_FILE"],
        step_delay=float(settings["SLUICE_STEP_DELAY"]),
    )
