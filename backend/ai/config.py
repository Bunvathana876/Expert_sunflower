"""Feature flag for the optional admin command interface."""

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    pass
else:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")


class AIConfig:
    """Retained flag for existing admin command deployments."""

    AI_ENABLED: bool = os.getenv("AI_ENABLED", "true").lower() == "true"


ai_config = AIConfig()
