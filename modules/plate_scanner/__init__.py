"""Plate scanner - trigger-based scan goi 1 lan -> 1 ket qua.

Khac voi `plate_recognition` (chi nhan frame), scanner gop:
- Doc frame tu camera
- Detect + OCR plate qua recognizer
- Tu dong log vao DB (optional)
- Tra ve ScanResult voi base64 frame/plate cho UI

Dung khi:
- HTTP API trigger (POST /api/plate/scan)
- IR sensor / GPIO button trigger
- CLI tool / debug command
"""

from modules.plate_scanner.base import BasePlateScanner, ScanResult
from modules.plate_scanner.on_demand_scanner import OnDemandPlateScanner
from modules.plate_scanner.ir_trigger import IRTriggerHandler

__all__ = [
    "BasePlateScanner",
    "ScanResult",
    "OnDemandPlateScanner",
    "IRTriggerHandler",
]
