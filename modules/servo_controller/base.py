"""Abstract base cho servo controller - API ten + goc."""

from abc import ABC, abstractmethod
from typing import Optional


class BaseServoController(ABC):
    """Servo truu tuong. Moi instance dai dien cho 1 servo co ten rieng.

    API:
        - `set_angle(angle)` -> bool: quay toi goc (Return True neu apply duoc
          len hardware; False neu stub/fail - KHONG raise tu public method).
        - `current_angle`: property, goc hien tai (None neu chua set).
        - `is_available()`: True neu san sang dieu khien hardware.
        - `cleanup()`: idempotent, safe tu __del__/signal/finally.
        - Ho tro context manager (`with servo: ...`).

    Attributes:
        name: Dinh danh servo (vd "barrier_in", "gate"). Non-empty string.
    """

    def __init__(self, name: str) -> None:
        if not isinstance(name, str):
            raise TypeError(
                f"Servo name phai la str, got {type(name).__name__}")
        stripped = name.strip()
        if not stripped:
            raise ValueError("Servo name phai la chuoi non-empty (khong space)")
        self.name = stripped
        self._current_angle: Optional[float] = None
        self._closed = False

    @abstractmethod
    def set_angle(self, angle) -> bool:
        """Quay servo toi goc `angle` (don vi do). Return bool (success)."""

    @property
    def current_angle(self) -> Optional[float]:
        """Goc hien tai cua servo (None neu chua set)."""
        return self._current_angle

    def is_available(self) -> bool:
        """True neu san sang dieu khien hardware. Override trong subclass."""
        return not self._closed

    def cleanup(self) -> None:
        """Idempotent cleanup. Override trong subclass + goi super().cleanup()."""
        self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.cleanup()
        return False

    def __del__(self):
        try:
            self.cleanup()
        except Exception:
            pass
