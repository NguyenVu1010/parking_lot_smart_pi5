"""Abstract base class cho camera source."""

from abc import ABC, abstractmethod

import numpy as np


class BaseCamera(ABC):
    """Camera source truu tuong.

    Moi backend (USB, RTSP, file mock, ...) chi can implement read() va release().
    Public API la non-blocking: read() tra ve frame moi nhat hoac None.
    """

    def __init__(self, resolution: tuple[int, int]) -> None:
        self.resolution = resolution

    @abstractmethod
    def read(self) -> np.ndarray | None:
        """Tra ve frame BGR moi nhat (numpy array) hoac None khi chua co."""

    @abstractmethod
    def release(self) -> None:
        """Dung thread/giai phong tai nguyen."""
