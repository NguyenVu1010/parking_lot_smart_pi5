"""Abstract base cho servo controller - API ten + goc."""

from abc import ABC, abstractmethod
from typing import Optional


class BaseServoController(ABC):
    """Servo truu tuong. Moi instance dai dien cho 1 servo co ten rieng.

    Dau vao chinh: tuy vao subclass, toi thieu nhan `name` (dinh danh) va 1
    phuong thuc `set_angle(angle)` de quay toi goc mong muon.

    Attributes:
        name: Dinh danh servo (vd "barrier_in", "gate").
    """

    def __init__(self, name: str) -> None:
        if not isinstance(name, str) or not name:
            raise ValueError(f"Servo name phai la chuoi khong rong, got {name!r}")
        self.name = name
        self._current_angle: Optional[float] = None

    @abstractmethod
    def set_angle(self, angle: float) -> None:
        """Quay servo toi goc `angle` (don vi do). Clamp theo range hardware."""

    @property
    def current_angle(self) -> Optional[float]:
        """Goc hien tai cua servo (None neu chua set)."""
        return self._current_angle

    def cleanup(self) -> None:
        """Giai phong hardware. Default no-op - override neu can."""
