"""Abstract base cho cum cong (servo + IR + 2 LEDs).

Moi cum cong co:
    - 1 servo (barrier)
    - 1 cam bien IR (phat hien vat can/xe)
    - 2 LED (do = dong, xanh = mo)

Base class cho phep ke thua de tao cac loai cum cong khac nhau (gate_in,
gate_out, gate_parking, ...) voi hanh vi custom.
"""

from abc import ABC, abstractmethod
from typing import Callable, Optional

STATE_OPEN = "OPEN"
STATE_CLOSED = "CLOSED"


class BaseGateCluster(ABC):
    """Cum cong truu tuong.

    Subclass phai implement:
        - open() -> bool
        - close() -> bool
        - is_obstacle() -> bool

    Public method KHONG raise - tra bool/None va log.

    Attributes:
        name: Dinh danh cum cong (vd "gate_in", "gate_out").
        state: "OPEN" hoac "CLOSED".
    """

    def __init__(self, name: str) -> None:
        if not isinstance(name, str):
            raise TypeError(
                f"name phai la str, got {type(name).__name__}")
        stripped = name.strip()
        if not stripped:
            raise ValueError("name phai non-empty (khong chi space)")
        self.name = stripped
        self._state = STATE_CLOSED
        self._closed_flag = False

    @abstractmethod
    def open(self) -> bool:
        """Mo barrier + bat LED xanh. Return True neu thuc thi thanh cong."""

    @abstractmethod
    def close(self) -> bool:
        """Dong barrier + bat LED do. Return True neu thuc thi thanh cong."""

    @abstractmethod
    def is_obstacle(self) -> bool:
        """True neu IR sensor phat hien vat can."""

    @property
    def state(self) -> str:
        """Trang thai hien tai: 'OPEN' hoac 'CLOSED'."""
        return self._state

    def toggle(self) -> bool:
        """Toggle giua OPEN va CLOSED."""
        if self._state == STATE_OPEN:
            return self.close()
        return self.open()

    def is_available(self) -> bool:
        """True neu cum con hoat dong (chua cleanup)."""
        return not self._closed_flag

    def on_obstacle(self, callback: Callable[[], None]) -> bool:
        """Dang ky callback goi khi IR sensor trigger.

        Default khong lam gi. Subclass co the override.
        Return True neu dang ky thanh cong.
        """
        return False

    def cleanup(self) -> None:
        """Idempotent. Default: chi danh dau closed. Subclass override de
        tat LED, dong servo, giai phong GPIO."""
        self._closed_flag = True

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

    def __repr__(self):
        return (f"<{type(self).__name__} name={self.name!r} "
                f"state={self._state}>")
