"""Web UI dashboard module for PLsm parking system."""

from modules.web_ui.server import create_web_app, add_recent_plate, get_recent_plates

__all__ = ["create_web_app", "add_recent_plate", "get_recent_plates"]


# === Last auto-scan result per gate (for Live tab UI display) ===
import threading as _threading
import time as _time

_LAST_SCAN_BY_GATE = {}
_LAST_SCAN_LOCK = _threading.Lock()


def set_last_scan(gate_name: str, summary: dict) -> None:
    """Luu summary tu auto-scan / IR trigger de Live tab UI hien thi."""
    if not gate_name or not isinstance(summary, dict):
        return
    with _LAST_SCAN_LOCK:
        # Add timestamp for client to detect new
        summary = dict(summary)
        summary["_ts"] = _time.time()
        _LAST_SCAN_BY_GATE[gate_name] = summary


def get_last_scan(gate_name: str):
    with _LAST_SCAN_LOCK:
        return _LAST_SCAN_BY_GATE.get(gate_name)
