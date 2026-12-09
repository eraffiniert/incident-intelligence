import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MODEL = "checkout-rules-v1"
MAX_EVIDENCE = 500
MAX_BODY_BYTES = 1024 * 1024


@dataclass(frozen=True)
class Settings:
    database: Path = ROOT / ".local" / "incidents.sqlite3"
    web: Path = ROOT / "apps" / "web" / "dist"
    run_seconds: int = 10
    tool_calls: int = 12

    @classmethod
    def from_env(cls) -> "Settings":
        if (
            os.getenv("LLM_PROVIDER", "mock") != "mock"
            or os.getenv("LIVE_API_ENABLED", "false").lower() != "false"
        ):
            raise ValueError(
                "This iteration supports LLM_PROVIDER=mock and LIVE_API_ENABLED=false."
            )

        defaults = cls()
        settings = cls(
            database=Path(os.getenv("INCIDENT_DB", str(defaults.database))),
            web=Path(os.getenv("WEB_DIST", str(defaults.web))),
            run_seconds=int(os.getenv("MAX_RUN_SECONDS", str(defaults.run_seconds))),
            tool_calls=int(os.getenv("MAX_TOOL_CALLS_PER_RUN", str(defaults.tool_calls))),
        )
        if not 1 <= settings.run_seconds <= 120 or not 1 <= settings.tool_calls <= 50:
            raise ValueError("Run limits are outside the supported range.")
        return settings
