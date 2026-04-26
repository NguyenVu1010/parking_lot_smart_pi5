"""Abstract base cho plate scanner: API trigger-based goi 1 lan -> ket qua scan."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ScanResult:
    """Ket qua 1 lan scan plate.

    Attributes:
        success: True neu doc duoc plate.
        plate_number: Chuoi bien so (vd "59A1-12345"), None neu khong doc duoc.
        confidence: 0.0-1.0, 0 neu khong detect duoc.
        image_path: Path den anh plate da save (data/plates/...).
        frame_b64: Base64 JPEG cua frame goc, kem bbox neu detected (cho UI).
        plate_b64: Base64 JPEG cua vung crop plate (cho UI).
        error: Mo ta loi neu success=False (vd "no_camera", "no_frame", "no_plate").
    """

    success: bool
    plate_number: str | None = None
    confidence: float = 0.0
    image_path: str | None = None
    frame_b64: str | None = None
    plate_b64: str | None = None
    error: str | None = None
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "detected": self.plate_number is not None,
            "plate_number": self.plate_number,
            "confidence": round(self.confidence, 2),
            "image_path": self.image_path,
            "frame": self.frame_b64,
            "plate_image": self.plate_b64,
            "error": self.error,
            **self.extra,
        }


class BasePlateScanner(ABC):
    """Trigger-based plate scanner: goi `scan_now()` -> 1 ScanResult.

    Khac voi `BasePlateRecognizer` (chi nhan 1 frame), scanner gop:
    - Doc frame tu camera
    - Detect + OCR plate
    - Optional: log vao DB
    - Optional: tra ve frame/plate b64 cho UI
    """

    @abstractmethod
    def scan_now(self, action: str = "IN", log_to_db: bool = True) -> ScanResult:
        """Trigger 1 lan scan.

        Args:
            action: "IN" hoac "OUT" - dung khi log vao DB.
            log_to_db: True -> tu log vao parking_log.csv neu doc duoc plate va co db.

        Returns:
            ScanResult. KHONG raise neu loi - tra success=False + error message.
        """

    def is_available(self) -> bool:
        """True neu scanner san sang (camera + recognizer init OK)."""
        return True
