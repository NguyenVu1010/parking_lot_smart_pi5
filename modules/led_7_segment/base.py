"""Abstract base cho LED 7-segment display driver."""

from abc import ABC, abstractmethod


class BaseLEDDisplay(ABC):
    """LED 7-segment truu tuong.

    Backend concrete (HC595, MAX7219, HT16K33 ...) implement it nhat 4 method:
      - show_number(n): hien so nguyen
      - clear(): tat het segment
      - cleanup(): giai phong hardware
      - is_available(): driver co drive duoc hardware khong

    Public method KHONG raise - tra False/None va log khi loi.
    """

    @abstractmethod
    def show_number(self, n) -> bool:
        """Hien so nguyen. Tra True neu thanh cong, False neu stub/fail."""

    @abstractmethod
    def clear(self) -> bool:
        """Tat tat ca segment."""

    @abstractmethod
    def cleanup(self) -> None:
        """Idempotent cleanup - giai phong GPIO."""

    @abstractmethod
    def is_available(self) -> bool:
        """True neu driver co the ghi xuong hardware."""
