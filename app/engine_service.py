import asyncio
from datetime import datetime, timezone

from app.config import get_engine_transition_seconds, get_sagemaker_metadata

_MAX_HISTORY_ITEMS = 10


class SageMakerEngineService:
    """In-memory mock controller for the SageMaker inference engine power state."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.is_running: bool = False
        self.last_changed_at: str | None = None
        self.last_changed_by: str | None = None
        self.history: list[dict[str, str]] = []

    def get_state(self) -> dict:
        """Return a snapshot of the current engine power state and metadata."""
        metadata = get_sagemaker_metadata()
        return {
            "is_running": self.is_running,
            "status_label": "Engine Running" if self.is_running else "Engine Stopped",
            "last_changed_at": self.last_changed_at,
            "last_changed_by": self.last_changed_by,
            "history": list(self.history),
            **metadata,
        }

    async def set_power(
        self, enabled: bool, actor: str, delay_seconds: float | None = None
    ) -> dict:
        """Transition the engine ON or OFF after a simulated startup/shutdown delay."""
        async with self._lock:
            delay = (
                get_engine_transition_seconds()
                if delay_seconds is None
                else max(0.0, delay_seconds)
            )
            if delay > 0:
                await asyncio.sleep(delay)

            timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            self.is_running = enabled
            self.last_changed_at = timestamp
            self.last_changed_by = actor

            self.history.insert(
                0,
                {
                    "action": "Turned ON" if enabled else "Turned OFF",
                    "state": "on" if enabled else "off",
                    "actor": actor,
                    "timestamp": timestamp,
                    "mode": "Mock",
                },
            )
            del self.history[_MAX_HISTORY_ITEMS:]
            return self.get_state()

    def reset(self) -> None:
        """Reset engine state and history back to initial defaults."""
        self.is_running = False
        self.last_changed_at = None
        self.last_changed_by = None
        self.history.clear()


engine_service = SageMakerEngineService()
