"""Abstract base cho vehicle direction detector."""

from abc import ABC, abstractmethod
from typing import Optional

import numpy as np


class BaseDirectionDetector(ABC):
    """Phat hien huong di chuyen cua xe (IN/OUT) tu video frame.

    Moi backend (MOG2 + virtual lines, optical flow, AI tracker, ...) chi can
    implement detect() va reset().
    """

    @abstractmethod
    def detect(self, frame: np.ndarray) -> Optional[str]:
        """Process 1 frame, tra ve "IN" / "OUT" hoac None khi chua co ket luan."""

    def reset(self) -> None:
        """Xoa state tracking. Mac dinh no-op, override neu can."""
