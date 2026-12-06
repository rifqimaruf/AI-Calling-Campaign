import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values


@dataclass(frozen=True)
class RetellReadSettings:
    api_key: str = field(repr=False)
    agent_id: str = field(repr=False)
    call_id: str = field(repr=False)

    @classmethod
    def load(cls, env_file: Path) -> "RetellReadSettings":
        values = dotenv_values(env_file, interpolate=False)
        names = ("RETELL_API_KEY", "RETELL_AGENT_ID", "RETELL_TEST_CALL_ID")
        configured = [(os.environ.get(name, values.get(name)) or "").strip() for name in names]
        missing = [name for name, value in zip(names, configured) if not value]
        if missing:
            raise ValueError("Set " + ", ".join(missing) + " in .env or the environment.")
        return cls(*configured)
