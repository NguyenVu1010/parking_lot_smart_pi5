"""Abstract base cho LCD character display driver."""

from abc import ABC, abstractmethod


class BaseLCDDisplay(ABC):
    """LCD character display truu tuong.

    Input chinh: string (hoac object co `__str__`). Output: hien thi.
    Public method KHONG raise - tra bool va log.
    """

    @abstractmethod
    def show(self, text) -> bool:
        """Hien text (co the nhieu dong qua '\\n'). Tu cat neu qua rong."""

    @abstractmethod
    def clear(self) -> bool:
        """Xoa toan bo man hinh, cursor ve (0, 0)."""

    @abstractmethod
    def cleanup(self) -> None:
        """Idempotent cleanup. Giai phong bus I2C / GPIO."""

    @abstractmethod
    def is_available(self) -> bool:
        """True neu driver drive duoc hardware."""
